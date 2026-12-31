/* L'HUD di FEYORA dentro i fotogrammi dei giochi OpenGL: emulatori e giochi nativi.
 *
 * OpenGL non ha i layer: la libreria si carica con LD_PRELOAD, solo in cio' che FEYORA avvia
 * da se' (legacy_frame.preload). Si mette davanti alle due funzioni che mostrano un
 * fotogramma, glXSwapBuffers ed eglSwapBuffers, comunque il gioco le cerchi.
 *
 * L'HUD si disegna in un contesto OpenGL a parte: quello del gioco non viene toccato, e non
 * c'e' nessuno stato da rimettere a posto. Senza nulla da mostrare non si crea nemmeno.
 */
#include "frame_shared.h"

#include <dlfcn.h>
#include <pthread.h>

#define EXPORT __attribute__((visibility("default")))

typedef void (*function)(void);
typedef function (*get_function)(const unsigned char *);
typedef void *(*dlsym_function)(void *, const char *);

/* Le poche costanti che servono: cosi' non si dipende dalle intestazioni OpenGL. */
enum {
    GL_TRIANGLE_STRIP = 5, GL_ONE = 1, GL_ONE_MINUS_SRC_ALPHA = 0x303, GL_BLEND = 0xBE2,
    GL_TEXTURE_2D = 0xDE1, GL_UNSIGNED_BYTE = 0x1401, GL_FLOAT = 0x1406, GL_RGBA = 0x1908,
    GL_NEAREST = 0x2600, GL_TEXTURE_MAG_FILTER = 0x2800, GL_TEXTURE_MIN_FILTER = 0x2801,
    GL_TEXTURE_WRAP_S = 0x2802, GL_TEXTURE_WRAP_T = 0x2803, GL_CLAMP_TO_EDGE = 0x812F,
    GL_FRAGMENT_SHADER = 0x8B30, GL_VERTEX_SHADER = 0x8B31, GL_LINK_STATUS = 0x8B82,
    GL_DRAW_BUFFER = 0xC01, GL_BACK = 0x405, GLX_DOUBLEBUFFER = 5, GLX_VISUAL_ID = 0x800B,
    GLX_SCREEN = 0x800C, GLX_FBCONFIG_ID = 0x8013, GLX_RGBA_TYPE = 0x8014, GLX_WIDTH = 0x801D,
    GLX_HEIGHT = 0x801E,
    EGL_CONFIG_ID = 0x3028, EGL_NONE = 0x3038, EGL_HEIGHT = 0x3056, EGL_WIDTH = 0x3057,
    EGL_DRAW = 0x3059, EGL_READ = 0x305A, EGL_CONTEXT_CLIENT_TYPE = 0x3097,
    EGL_CONTEXT_CLIENT_VERSION = 0x3098, EGL_OPENGL_ES_API = 0x30A0, EGL_OPENGL_API = 0x30A2,
};

#define GL_FUNCTIONS(X) \
    X(void, Viewport, (int, int, int, int)) X(void, Enable, (unsigned)) \
    X(void, GetIntegerv, (unsigned, int *)) \
    X(void, BlendFuncSeparate, (unsigned, unsigned, unsigned, unsigned)) \
    X(void, GenTextures, (int, unsigned *)) X(void, BindTexture, (unsigned, unsigned)) \
    X(void, TexParameteri, (unsigned, unsigned, int)) \
    X(void, TexImage2D, (unsigned, int, int, int, int, int, unsigned, unsigned, const void *)) \
    X(void, TexSubImage2D, (unsigned, int, int, int, int, int, unsigned, unsigned, const void *)) \
    X(unsigned, CreateShader, (unsigned)) X(unsigned, CreateProgram, (void)) \
    X(void, ShaderSource, (unsigned, int, const char *const *, const int *)) \
    X(void, CompileShader, (unsigned)) X(void, AttachShader, (unsigned, unsigned)) \
    X(void, BindAttribLocation, (unsigned, unsigned, const char *)) \
    X(void, LinkProgram, (unsigned)) X(void, GetProgramiv, (unsigned, unsigned, int *)) \
    X(void, UseProgram, (unsigned)) X(int, GetUniformLocation, (unsigned, const char *)) \
    X(void, Uniform1f, (int, float)) X(void, EnableVertexAttribArray, (unsigned)) \
    X(void, VertexAttribPointer, (unsigned, int, unsigned, unsigned char, int, const void *)) \
    X(void, DrawArrays, (unsigned, int, int))

struct target {                 /* una superficie su cui il gioco disegna */
    void *display;
    uintptr_t surface;
    bool egl, failed, ready;
    int width, height, opacity;
    void *context;
    struct feyora_link link;
    uint64_t used;
    unsigned textures[FEYORA_PLANES];
    uint32_t sequences[FEYORA_PLANES];
    struct feyora_image shown[FEYORA_PLANES];
#define MEMBER(result, name, arguments) result (*name) arguments;
    GL_FUNCTIONS(MEMBER)
#undef MEMBER
};

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct target targets[8];

/* ------------------------------------------------------------ le funzioni vere */
static dlsym_function real_dlsym(void) {
    static dlsym_function found;
    static const char *const versions[] = {"GLIBC_2.34", "GLIBC_2.2.5", "GLIBC_2.0"};
    for (size_t index = 0; !found && index < sizeof(versions) / sizeof(*versions); ++index)
        found = (dlsym_function)dlvsym(RTLD_NEXT, "dlsym", versions[index]);
    return found;
}

/* Il gioco puo' aver aperto la libreria per conto suo: allora RTLD_NEXT non la vede. */
static void *real(bool egl, const char *name) {
    void *found = real_dlsym()(RTLD_NEXT, name);
    if (!found) {
        void *library = dlopen(egl ? "libEGL.so.1" : "libGLX.so.0", RTLD_LAZY);
        if (!library && !egl)
            library = dlopen("libGL.so.1", RTLD_LAZY);
        found = library ? real_dlsym()(library, name) : NULL;
    }
    return found;
}

#define REAL(egl, result, name, arguments) \
    static result (*next) arguments; \
    if (!next) next = (result (*) arguments)real(egl, name)

/* ------------------------------------------------------------ disegno */
static const char vertex_code[] =
    "attribute vec4 corner; varying vec2 point;"
    "void main() { point = corner.zw; gl_Position = vec4(corner.xy, 0.0, 1.0); }";
/* I byte di Cairo sono blu, verde, rosso, alfa. */
static const char fragment_code[] =
    "uniform sampler2D hud; uniform float opacity; varying vec2 point;"
    "void main() { gl_FragColor = texture2D(hud, point).bgra * opacity; }";

static unsigned shader(struct target *gl, unsigned kind, const char *code, bool mobile) {
    const char *parts[] = {mobile ? "#version 100\nprecision mediump float;\n" : "#version 120\n",
                           code};
    unsigned made = gl->CreateShader(kind);
    gl->ShaderSource(made, 2, parts, NULL);
    gl->CompileShader(made);
    return made;
}

/* Una volta per superficie, nel contesto dell'HUD appena reso attivo. */
static bool prepare(struct target *gl, get_function get, bool mobile) {
#define LOAD(result, name, arguments) \
    if (!(gl->name = (result (*) arguments)get((const unsigned char *)"gl" #name))) return false;
    GL_FUNCTIONS(LOAD)
#undef LOAD
    unsigned program = gl->CreateProgram();
    int linked = 0, buffer = 0;
    if (!mobile)
        gl->GetIntegerv(GL_DRAW_BUFFER, &buffer);
    if (!mobile && buffer != GL_BACK)   /* l'HUD finirebbe dove non si vede */
        return false;
    gl->AttachShader(program, shader(gl, GL_VERTEX_SHADER, vertex_code, mobile));
    gl->AttachShader(program, shader(gl, GL_FRAGMENT_SHADER, fragment_code, mobile));
    gl->BindAttribLocation(program, 0, "corner");
    gl->LinkProgram(program);
    gl->GetProgramiv(program, GL_LINK_STATUS, &linked);
    if (!linked)
        return false;
    gl->UseProgram(program);
    gl->opacity = gl->GetUniformLocation(program, "opacity");
    gl->Enable(GL_BLEND);
    gl->BlendFuncSeparate(GL_ONE, GL_ONE_MINUS_SRC_ALPHA, 0, GL_ONE);
    gl->EnableVertexAttribArray(0);
    gl->GenTextures(FEYORA_PLANES, gl->textures);
    for (unsigned plane = 0; plane < FEYORA_PLANES; ++plane) {
        gl->BindTexture(GL_TEXTURE_2D, gl->textures[plane]);
        gl->TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        gl->TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        gl->TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        gl->TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        gl->TexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, (int)feyora_side((uint32_t)gl->width, plane),
                       (int)feyora_side((uint32_t)gl->height, plane), 0, GL_RGBA, GL_UNSIGNED_BYTE,
                       NULL);
    }
    return true;
}

static void refresh(struct target *gl, unsigned plane) {
    struct feyora_image image;
    uint32_t sequence;
    for (int attempt = 0; attempt < 3; ++attempt) {
        const void *pixels = feyora_picture(&gl->link, plane, &sequence, &image);
        if (!pixels || sequence == gl->sequences[plane])
            return;
        gl->TexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, (int)image.width, (int)image.height, GL_RGBA,
                          GL_UNSIGNED_BYTE, pixels);
        gl->shown[plane] = image;
        if (feyora_whole(gl->link.header, plane, sequence)) {
            gl->sequences[plane] = sequence;
            return;
        }
    }
}

static void draw(struct target *gl, const float *opacity) {
    float wide = (float)gl->width, tall = (float)gl->height;
    gl->Viewport(0, 0, gl->width, gl->height);
    for (unsigned plane = FEYORA_PLANES; plane-- > 0;) {    /* il pannello sopra il contatore */
        if (!(opacity[plane] > 0))
            continue;
        gl->BindTexture(GL_TEXTURE_2D, gl->textures[plane]);
        refresh(gl, plane);
        if (!gl->sequences[plane])
            continue;
        struct feyora_image *image = &gl->shown[plane];
        float left = (float)image->x / wide * 2 - 1, top = 1 - (float)image->y / tall * 2;
        float right = left + (float)image->width / wide * 2;
        float bottom = top - (float)image->height / tall * 2;
        float u = (float)image->width / (float)feyora_side((uint32_t)gl->width, plane);
        float v = (float)image->height / (float)feyora_side((uint32_t)gl->height, plane);
        const float corners[] = {left, top, 0, 0, right, top, u, 0,
                                 left, bottom, 0, v, right, bottom, u, v};
        gl->VertexAttribPointer(0, 4, GL_FLOAT, 0, 0, corners);
        gl->Uniform1f(gl->opacity, opacity[plane]);
        gl->DrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        __atomic_store_n(&gl->link.header->planes[plane].drawn, gl->sequences[plane],
                         __ATOMIC_RELEASE);
    }
}

/* ------------------------------------------------------------ superfici */
static void drop_context(struct target *target) {
    if (target->context && target->egl) {
        REAL(true, unsigned, "eglDestroyContext", (void *, void *));
        next(target->display, target->context);
    } else if (target->context) {
        REAL(false, void, "glXDestroyContext", (void *, void *));
        next(target->display, target->context);
    }
    target->context = NULL;
    target->ready = target->failed = false;
    memset(target->sequences, 0, sizeof(target->sequences));
}

static struct target *target_of(void *display, uintptr_t surface, bool egl, int width, int height) {
    struct target *found = NULL, *oldest = &targets[0];
    for (size_t index = 0; index < sizeof(targets) / sizeof(*targets); ++index) {
        struct target *item = &targets[index];
        if (item->display == display && item->surface == surface && item->egl == egl)
            found = item;
        if (item->used < oldest->used)
            oldest = item;
    }
    if (!found || found->width != width || found->height != height) {
        found = found ? found : oldest;
        if (found->display == display)      /* su un altro display potrebbe essere gia' chiuso */
            drop_context(found);
        if (found->display)
            feyora_disconnect(&found->link);
        memset(found, 0, sizeof(*found));
        found->display = display, found->surface = surface, found->egl = egl;
        found->width = width, found->height = height;
        feyora_open(&found->link, egl ? 0 : surface, (uint32_t)width, (uint32_t)height, 1);
    }
    found->used = feyora_now();
    return found;
}

/* Vero se c'e' qualcosa da mostrare in questo fotogramma. */
static bool visible(struct target *target, float *opacity) {
    struct feyora_header *header = feyora_poll(&target->link);
    bool any = false;
    if (!header)
        return false;
    feyora_frame(&target->link, header);
    for (unsigned plane = 0; plane < FEYORA_PLANES; ++plane)
        any |= (opacity[plane] = feyora_opacity(header, plane)) > 0;
    return any && !target->failed;
}

static void finish(struct target *target, get_function get, bool mobile, const float *opacity) {
    if (!target->ready)
        target->failed = !(target->ready = prepare(target, get, mobile));
    if (target->ready)
        draw(target, opacity);
}

/* La configurazione con cui e' nata la finestra. glXQueryContext la dice solo per i contesti
 * creati in modo moderno; per gli altri si parte dal tipo di finestra (il "visual"). */
static void *glx_config(void *display, void *game, unsigned long window) {
    struct { int place[6]; void *visual; long rest[32]; } attributes = {0};     /* XWindowAttributes */
    int (*query)(void *, void *, int, int *) = (int (*)(void *, void *, int, int *))
        real(false, "glXQueryContext");
    int (*detail)(void *, void *, int, int *) = (int (*)(void *, void *, int, int *))
        real(false, "glXGetFBConfigAttrib");
    void **(*list)(void *, int, int *) = (void **(*)(void *, int, int *))
        real(false, "glXGetFBConfigs");
    int (*look)(void *, unsigned long, void *) = (int (*)(void *, unsigned long, void *))
        real_dlsym()(RTLD_DEFAULT, "XGetWindowAttributes");
    unsigned long (*identify)(void *) = (unsigned long (*)(void *))
        real_dlsym()(RTLD_DEFAULT, "XVisualIDFromVisual");
    int (*release)(void *) = (int (*)(void *))real_dlsym()(RTLD_DEFAULT, "XFree");
    int screen = 0, wanted = 0, count = 0;
    if (!query || !detail || !list)
        return NULL;
    query(display, game, GLX_SCREEN, &screen);
    query(display, game, GLX_FBCONFIG_ID, &wanted);
    bool known = wanted > 0;
    if (!known) {
        if (!look || !identify || !look(display, window, &attributes) || !attributes.visual)
            return NULL;
        wanted = (int)identify(attributes.visual);
    }
    void **configs = list(display, screen, &count), *found = NULL;
    for (int index = 0; configs && !found && index < count; ++index) {
        int value = 0, twice = 0;
        detail(display, configs[index], known ? GLX_FBCONFIG_ID : GLX_VISUAL_ID, &value);
        detail(display, configs[index], GLX_DOUBLEBUFFER, &twice);
        if (value == wanted && twice)
            found = configs[index];
    }
    if (configs && release)
        release(configs);
    return found;
}

static void glx_frame(void *display, unsigned long drawable) {
    REAL(false, void *, "glXGetCurrentContext", (void));
    static unsigned long (*current_draw)(void), (*current_read)(void);
    static int (*make_current)(void *, unsigned long, unsigned long, void *);
    static void (*query_drawable)(void *, unsigned long, int, unsigned *);
    static void *(*create)(void *, void *, int, void *, int);
    static get_function get;
    if (!get) {
        current_draw = (unsigned long (*)(void))real(false, "glXGetCurrentDrawable");
        current_read = (unsigned long (*)(void))real(false, "glXGetCurrentReadDrawable");
        make_current = (int (*)(void *, unsigned long, unsigned long, void *))
            real(false, "glXMakeContextCurrent");
        query_drawable = (void (*)(void *, unsigned long, int, unsigned *))
            real(false, "glXQueryDrawable");
        create = (void *(*)(void *, void *, int, void *, int))real(false, "glXCreateNewContext");
        get = (get_function)real(false, "glXGetProcAddressARB");
    }
    void *game = next && get && query_drawable && make_current && create && current_draw &&
        current_read ? next() : NULL;
    unsigned width = 0, height = 0;
    float opacity[FEYORA_PLANES];
    if (!game)
        return;
    query_drawable(display, drawable, GLX_WIDTH, &width);
    query_drawable(display, drawable, GLX_HEIGHT, &height);
    struct target *target = target_of(display, drawable, false, (int)width, (int)height);
    if (!visible(target, opacity))
        return;
    if (!target->context) {
        void *config = glx_config(display, game, drawable);
        if (config)
            target->context = create(display, config, GLX_RGBA_TYPE, NULL, 1);
        target->failed = !target->context;
    }
    unsigned long draws = current_draw(), reads = current_read();
    if (target->context && make_current(display, drawable, drawable, target->context)) {
        finish(target, get, false, opacity);
        make_current(display, draws, reads, game);
    }
}

static void egl_frame(void *display, void *surface) {
    REAL(true, void *, "eglGetCurrentContext", (void));
    static void *(*current_surface)(int), *(*create)(void *, void *, void *, const int *);
    static unsigned (*query_context)(void *, void *, int, int *), (*query_surface)(
        void *, void *, int, int *), (*choose)(void *, const int *, void **, int, int *),
        (*make_current)(void *, void *, void *, void *), (*bind)(unsigned), (*current_api)(void);
    static get_function get;
    if (!get) {
        current_surface = (void *(*)(int))real(true, "eglGetCurrentSurface");
        create = (void *(*)(void *, void *, void *, const int *))real(true, "eglCreateContext");
        query_context = (unsigned (*)(void *, void *, int, int *))real(true, "eglQueryContext");
        query_surface = (unsigned (*)(void *, void *, int, int *))real(true, "eglQuerySurface");
        choose = (unsigned (*)(void *, const int *, void **, int, int *))
            real(true, "eglChooseConfig");
        make_current = (unsigned (*)(void *, void *, void *, void *))real(true, "eglMakeCurrent");
        bind = (unsigned (*)(unsigned))real(true, "eglBindAPI");
        current_api = (unsigned (*)(void))real(true, "eglQueryAPI");
        get = (get_function)real(true, "eglGetProcAddress");
    }
    void *game = next && get && query_context && query_surface && choose && make_current && bind &&
        create ? next() : NULL;
    int width = 0, height = 0, kind = EGL_OPENGL_ES_API;
    float opacity[FEYORA_PLANES];
    if (!game)
        return;
    query_surface(display, surface, EGL_WIDTH, &width);
    query_surface(display, surface, EGL_HEIGHT, &height);
    struct target *target = target_of(display, (uintptr_t)surface, true, width, height);
    if (!visible(target, opacity))
        return;
    query_context(display, game, EGL_CONTEXT_CLIENT_TYPE, &kind);
    unsigned api = current_api();
    bind((unsigned)kind);       /* eglCreateContext ed eglMakeCurrent dipendono da questo */
    if (!target->context) {
        int config[] = {EGL_CONFIG_ID, 0, EGL_NONE}, count = 0;
        const int mobile[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE}, normal[] = {EGL_NONE};
        void *found = NULL;
        query_context(display, game, EGL_CONFIG_ID, &config[1]);
        if (config[1] && choose(display, config, &found, 1, &count) && count)
            target->context = create(display, found, NULL,
                                     kind == EGL_OPENGL_ES_API ? mobile : normal);
        target->failed = !target->context;
    }
    void *draws = current_surface(EGL_DRAW), *reads = current_surface(EGL_READ);
    if (target->context && make_current(display, surface, surface, target->context)) {
        finish(target, get, kind == EGL_OPENGL_ES_API, opacity);
        make_current(display, draws, reads, game);
    }
    bind(api);
}

/* ------------------------------------------------------------ funzioni sostituite */
EXPORT void glXSwapBuffers(void *display, unsigned long drawable) {
    REAL(false, void, "glXSwapBuffers", (void *, unsigned long));
    pthread_mutex_lock(&lock);
    if (!feyora_restricted())
        glx_frame(display, drawable);
    pthread_mutex_unlock(&lock);
    if (next)
        next(display, drawable);
}

EXPORT unsigned eglSwapBuffers(void *display, void *surface) {
    REAL(true, unsigned, "eglSwapBuffers", (void *, void *));
    pthread_mutex_lock(&lock);
    if (!feyora_restricted())
        egl_frame(display, surface);
    pthread_mutex_unlock(&lock);
    return next ? next(display, surface) : 0;
}

EXPORT function glXGetProcAddressARB(const unsigned char *name);
EXPORT function glXGetProcAddress(const unsigned char *name);
EXPORT function eglGetProcAddress(const unsigned char *name);

static void *replacement(const char *name) {
    static const struct { const char *name; void *function; } known[] = {
        {"glXSwapBuffers", (void *)glXSwapBuffers}, {"eglSwapBuffers", (void *)eglSwapBuffers},
        {"glXGetProcAddressARB", (void *)glXGetProcAddressARB},
        {"glXGetProcAddress", (void *)glXGetProcAddress},
        {"eglGetProcAddress", (void *)eglGetProcAddress}};
    if (name && (!strncmp(name, "glX", 3) || !strncmp(name, "egl", 3)))
        for (size_t index = 0; index < sizeof(known) / sizeof(*known); ++index)
            if (!strcmp(name, known[index].name))
                return known[index].function;
    return NULL;
}

EXPORT function glXGetProcAddressARB(const unsigned char *name) {
    REAL(false, function, "glXGetProcAddressARB", (const unsigned char *));
    function found = next ? next(name) : NULL, mine = (function)replacement((const char *)name);
    return found && mine ? mine : found;
}

EXPORT function glXGetProcAddress(const unsigned char *name) {
    return glXGetProcAddressARB(name);
}

EXPORT function eglGetProcAddress(const unsigned char *name) {
    REAL(true, function, "eglGetProcAddress", (const unsigned char *));
    function found = next ? next(name) : NULL, mine = (function)replacement((const char *)name);
    return found && mine ? mine : found;
}

/* SDL e molti emulatori aprono libGL da soli e cercano le funzioni li' dentro. Con RTLD_NEXT
 * invece chiede un altro gancio, come quello di Steam: riavere questo creerebbe un giro senza
 * fine. Per tutto il resto si salta alla funzione vera, che guarda da dove e' chiamata. */
EXPORT void *dlsym(void *handle, const char *name) {
    void *mine = handle == RTLD_NEXT ? NULL : replacement(name);
    dlsym_function next = real_dlsym();
    if (mine)
        return next(handle, name) ? mine : NULL;
    return next(handle, name);
}
