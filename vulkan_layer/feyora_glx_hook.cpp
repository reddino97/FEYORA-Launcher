#include <algorithm>
#include <array>
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <mutex>
#include <string>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>
#include <dlfcn.h>
#include <GL/gl.h>
#include <GL/glx.h>

namespace {

constexpr uint32_t kHudMagic = 0x46594844;

struct SharedHudState {
    uint32_t magic;
    uint32_t visible;
    uint32_t selected;
    uint32_t rendered;
};

struct Rect {
    int x;
    int y;
    int width;
    int height;
};

std::mutex g_state_mutex;
std::string g_state_path;
int g_state_fd = -1;
SharedHudState *g_shared_state = nullptr;
uint32_t g_state_open_attempts = 0;
std::atomic<bool> g_logged_hook{false};
std::atomic<bool> g_logged_draw{false};
std::atomic<bool> g_logged_resolve_failure{false};
std::atomic<bool> g_logged_state_failure{false};

void log_message(const char *message) {
    std::fprintf(stderr, "[FEYORA HUD GLX] %s\n", message);
}

bool read_shared_state(uint32_t *visible, uint32_t *selected) {
    std::lock_guard<std::mutex> lock(g_state_mutex);
    if (g_state_path.empty()) {
        const char *path = std::getenv("FEYORA_HUD_STATE_PATH");
        if (path && path[0] != '\0') {
            g_state_path = path;
        }
    }
    if (!g_shared_state && !g_state_path.empty() &&
        ++g_state_open_attempts >= 6) {
        g_state_open_attempts = 0;
        const int fd = open(g_state_path.c_str(), O_RDWR | O_CLOEXEC);
        if (fd >= 0) {
            struct stat info {};
            if (fstat(fd, &info) == 0 &&
                info.st_size >= static_cast<off_t>(sizeof(SharedHudState))) {
                void *mapping = mmap(nullptr, sizeof(SharedHudState),
                                     PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
                if (mapping != MAP_FAILED) {
                    g_state_fd = fd;
                    g_shared_state = static_cast<SharedHudState *>(mapping);
                } else {
                    close(fd);
                }
            } else {
                close(fd);
            }
        }
        if (!g_shared_state && !g_logged_state_failure.exchange(true)) {
            log_message("Could not connect to FEYORA HUD state.");
        }
    }
    if (!g_shared_state ||
        __atomic_load_n(&g_shared_state->magic, __ATOMIC_RELAXED) != kHudMagic) {
        return false;
    }
    *visible = __atomic_load_n(&g_shared_state->visible, __ATOMIC_RELAXED);
    *selected = __atomic_load_n(&g_shared_state->selected, __ATOMIC_RELAXED);
    return true;
}

void append_rect(std::vector<Rect> &rectangles, int x, int y, int width,
                 int height, int extent_width, int extent_height) {
    const int left = std::clamp(x, 0, extent_width);
    const int top = std::clamp(y, 0, extent_height);
    const int right = std::clamp(x + width, 0, extent_width);
    const int bottom = std::clamp(y + height, 0, extent_height);
    if (right > left && bottom > top) {
        rectangles.push_back({left, top, right - left, bottom - top});
    }
}

std::array<uint8_t, 7> glyph(char character) {
    switch (character) {
    case 'A': return {14, 17, 17, 31, 17, 17, 17};
    case 'B': return {30, 17, 17, 30, 17, 17, 30};
    case 'C': return {14, 17, 16, 16, 16, 17, 14};
    case 'D': return {30, 17, 17, 17, 17, 17, 30};
    case 'E': return {31, 16, 16, 30, 16, 16, 31};
    case 'F': return {31, 16, 16, 30, 16, 16, 16};
    case 'G': return {14, 17, 16, 23, 17, 17, 15};
    case 'H': return {17, 17, 17, 31, 17, 17, 17};
    case 'I': return {14, 4, 4, 4, 4, 4, 14};
    case 'J': return {7, 2, 2, 2, 18, 18, 12};
    case 'K': return {17, 18, 20, 24, 20, 18, 17};
    case 'L': return {16, 16, 16, 16, 16, 16, 31};
    case 'M': return {17, 27, 21, 21, 17, 17, 17};
    case 'N': return {17, 25, 21, 19, 17, 17, 17};
    case 'O': return {14, 17, 17, 17, 17, 17, 14};
    case 'P': return {30, 17, 17, 30, 16, 16, 16};
    case 'Q': return {14, 17, 17, 17, 21, 18, 13};
    case 'R': return {30, 17, 17, 30, 20, 18, 17};
    case 'S': return {15, 16, 16, 14, 1, 1, 30};
    case 'T': return {31, 4, 4, 4, 4, 4, 4};
    case 'U': return {17, 17, 17, 17, 17, 17, 14};
    case 'V': return {17, 17, 17, 17, 17, 10, 4};
    case 'W': return {17, 17, 17, 21, 21, 21, 10};
    case 'X': return {17, 17, 10, 4, 10, 17, 17};
    case 'Y': return {17, 17, 10, 4, 4, 4, 4};
    case 'Z': return {31, 1, 2, 4, 8, 16, 31};
    case '+': return {0, 4, 4, 31, 4, 4, 0};
    case '-': return {0, 0, 0, 31, 0, 0, 0};
    default: return {0, 0, 0, 0, 0, 0, 0};
    }
}

void append_text(std::vector<Rect> &rectangles, const char *text, int x, int y,
                 int scale, int width, int height) {
    int cursor = 0;
    for (const char *character = text; *character; ++character) {
        const auto rows = glyph(*character);
        for (int row = 0; row < 7; ++row) {
            int column = 0;
            while (column < 5) {
                while (column < 5 && !(rows[row] & (1u << (4 - column)))) {
                    ++column;
                }
                const int start = column;
                while (column < 5 && (rows[row] & (1u << (4 - column)))) {
                    ++column;
                }
                if (column > start) {
                    append_rect(rectangles, x + (cursor + start) * scale,
                                y + row * scale, (column - start) * scale,
                                scale, width, height);
                }
            }
        }
        cursor += 6;
    }
}

void clear_rectangles(const std::vector<Rect> &rectangles, int height,
                      const GLfloat rgba[4]) {
    glClearColor(rgba[0], rgba[1], rgba[2], rgba[3]);
    for (const auto &rect : rectangles) {
        glScissor(rect.x, height - rect.y - rect.height, rect.width, rect.height);
        glClear(GL_COLOR_BUFFER_BIT);
    }
}

bool draw_hud(int width, int height, uint32_t selected) {
    const int panel_width = std::min(1200, width - 80);
    const int panel_height = std::min(360, height - 80);
    if (panel_width < 520 || panel_height < 330) {
        return false;
    }

    GLint old_scissor[4]{};
    GLfloat old_clear_color[4]{};
    const GLboolean scissor_was_enabled = glIsEnabled(GL_SCISSOR_TEST);
    glGetIntegerv(GL_SCISSOR_BOX, old_scissor);
    glGetFloatv(GL_COLOR_CLEAR_VALUE, old_clear_color);
    glEnable(GL_SCISSOR_TEST);

    const int panel_x = (width - panel_width) / 2;
    const int panel_y = height - panel_height - 60;
    std::vector<Rect> panel;
    std::vector<Rect> accent;
    std::vector<Rect> buttons;
    std::vector<Rect> selected_button;
    std::vector<Rect> text;
    std::vector<Rect> selected_text;
    append_rect(panel, panel_x, panel_y, panel_width, panel_height, width, height);
    append_rect(accent, panel_x, panel_y, panel_width, 10, width, height);
    append_rect(accent, panel_x + 24, panel_y + 76, panel_width - 48, 4,
                width, height);

    constexpr int gap = 12;
    const int button_width = (panel_width - 48 - gap * 3) / 4;
    const int button_y = panel_y + 135;
    constexpr int button_height = 150;
    const char *labels[] = {"VOL-", "MUTE", "VOL+", "RESUME"};
    for (uint32_t index = 0; index < 4; ++index) {
        const int button_x = panel_x + 24 + static_cast<int>(index) *
            (button_width + gap);
        auto &target = index == selected % 4 ? selected_button : buttons;
        append_rect(target, button_x, button_y, button_width, button_height,
                    width, height);
        const int scale = 4;
        const int text_width =
            (static_cast<int>(std::strlen(labels[index])) * 6 - 1) * scale;
        append_text(index == selected % 4 ? selected_text : text, labels[index],
                    button_x + (button_width - text_width) / 2,
                    button_y + (button_height - 7 * scale) / 2,
                    scale, width, height);
    }
    append_text(text, "FEYORA CONTROL CENTER", panel_x + 24, panel_y + 27,
                3, width, height);
    append_text(text, "GUIDE CLOSE  A SELECT  DPAD MOVE",
                panel_x + 24, panel_y + 91, 2, width, height);

    constexpr GLfloat panel_color[] = {0.012f, 0.020f, 0.028f, 1.0f};
    constexpr GLfloat accent_color[] = {0.72f, 0.96f, 0.20f, 1.0f};
    constexpr GLfloat button_color[] = {0.12f, 0.18f, 0.21f, 1.0f};
    constexpr GLfloat text_color[] = {0.93f, 0.94f, 1.0f, 1.0f};
    constexpr GLfloat selected_text_color[] = {0.025f, 0.035f, 0.025f, 1.0f};
    clear_rectangles(panel, height, panel_color);
    clear_rectangles(accent, height, accent_color);
    clear_rectangles(buttons, height, button_color);
    clear_rectangles(selected_button, height, accent_color);
    clear_rectangles(text, height, text_color);
    clear_rectangles(selected_text, height, selected_text_color);

    glClearColor(old_clear_color[0], old_clear_color[1],
                 old_clear_color[2], old_clear_color[3]);
    glScissor(old_scissor[0], old_scissor[1], old_scissor[2], old_scissor[3]);
    if (!scissor_was_enabled) {
        glDisable(GL_SCISSOR_TEST);
    }
    return true;
}

} // namespace

extern "C" void glXSwapBuffers(Display *display, GLXDrawable drawable) {
    using SwapBuffers = void (*)(Display *, GLXDrawable);
    static auto next_swap_buffers =
        reinterpret_cast<SwapBuffers>(dlsym(RTLD_NEXT, "glXSwapBuffers"));
    if (!next_swap_buffers) {
        if (!g_logged_resolve_failure.exchange(true)) {
            log_message("Could not resolve the next glXSwapBuffers implementation.");
        }
        return;
    }

    if (!g_logged_hook.exchange(true)) {
        log_message("Intercepted OpenGL GLX swap buffers.");
    }
    if (glXGetCurrentContext()) {
        uint32_t visible = 0;
        uint32_t selected = 0;
        if (read_shared_state(&visible, &selected)) {
            if (!visible) {
                __atomic_store_n(&g_shared_state->rendered, 0, __ATOMIC_RELEASE);
            } else {
                __atomic_store_n(&g_shared_state->rendered, 0, __ATOMIC_RELEASE);
                unsigned int width = 0;
                unsigned int height = 0;
                glXQueryDrawable(display, drawable, GLX_WIDTH, &width);
                glXQueryDrawable(display, drawable, GLX_HEIGHT, &height);
                if (width == 0 || height == 0) {
                    GLint viewport[4]{};
                    glGetIntegerv(GL_VIEWPORT, viewport);
                    width = static_cast<unsigned int>(std::max(0, viewport[2]));
                    height = static_cast<unsigned int>(std::max(0, viewport[3]));
                }
                if (draw_hud(static_cast<int>(width), static_cast<int>(height),
                             selected)) {
                    __atomic_store_n(&g_shared_state->rendered, 1, __ATOMIC_RELEASE);
                    if (!g_logged_draw.exchange(true)) {
                        log_message("Rendered FEYORA HUD into the OpenGL game frame.");
                    }
                }
            }
        }
    }
    next_swap_buffers(display, drawable);
}
