#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include <vulkan/vk_layer.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <memory>
#include <mutex>
#include <string>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <unordered_map>
#include <vector>

namespace {

constexpr char kLayerName[] = "VK_LAYER_FEYORA_gamescope_hud";
constexpr uint32_t kHudMagic = 0x46594844;

struct SharedHudState {
    uint32_t magic;
    uint32_t visible;
    uint32_t selected;
    uint32_t rendered;
};

struct InstanceState {
    PFN_vkGetInstanceProcAddr next_gipa = nullptr;
    PFN_vkGetDeviceProcAddr next_gdpa = nullptr;
    PFN_vkEnumeratePhysicalDevices enumerate_physical_devices = nullptr;
    PFN_vkGetPhysicalDeviceQueueFamilyProperties get_queue_family_properties = nullptr;
    PFN_vkGetPhysicalDeviceSurfaceCapabilitiesKHR get_surface_capabilities = nullptr;
    PFN_vkCreateDevice create_device = nullptr;
    PFN_vkDestroyInstance destroy_instance = nullptr;
};

struct SwapchainResources {
    VkFormat format = VK_FORMAT_UNDEFINED;
    VkExtent2D extent{};
    VkRenderPass render_pass = VK_NULL_HANDLE;
    std::vector<VkImage> images;
    std::vector<VkImageView> image_views;
    std::vector<VkFramebuffer> framebuffers;
    std::vector<VkCommandBuffer> command_buffers;
    std::vector<VkSemaphore> present_semaphores;
};

struct DeviceState {
    VkDevice device = VK_NULL_HANDLE;
    VkPhysicalDevice physical_device = VK_NULL_HANDLE;
    PFN_vkGetDeviceProcAddr next_gdpa = nullptr;
    PFN_vkGetPhysicalDeviceSurfaceCapabilitiesKHR get_surface_capabilities = nullptr;
    PFN_vkDestroyDevice destroy_device = nullptr;
    PFN_vkCreateCommandPool create_command_pool = nullptr;
    PFN_vkDestroyCommandPool destroy_command_pool = nullptr;
    PFN_vkAllocateCommandBuffers allocate_command_buffers = nullptr;
    PFN_vkFreeCommandBuffers free_command_buffers = nullptr;
    PFN_vkResetCommandBuffer reset_command_buffer = nullptr;
    PFN_vkBeginCommandBuffer begin_command_buffer = nullptr;
    PFN_vkEndCommandBuffer end_command_buffer = nullptr;
    PFN_vkCmdBeginRenderPass cmd_begin_render_pass = nullptr;
    PFN_vkCmdClearAttachments cmd_clear_attachments = nullptr;
    PFN_vkCmdEndRenderPass cmd_end_render_pass = nullptr;
    PFN_vkCreateRenderPass create_render_pass = nullptr;
    PFN_vkDestroyRenderPass destroy_render_pass = nullptr;
    PFN_vkCreateImageView create_image_view = nullptr;
    PFN_vkDestroyImageView destroy_image_view = nullptr;
    PFN_vkCreateFramebuffer create_framebuffer = nullptr;
    PFN_vkDestroyFramebuffer destroy_framebuffer = nullptr;
    PFN_vkCreateSemaphore create_semaphore = nullptr;
    PFN_vkDestroySemaphore destroy_semaphore = nullptr;
    PFN_vkGetSwapchainImagesKHR get_swapchain_images = nullptr;
    PFN_vkCreateSwapchainKHR create_swapchain = nullptr;
    PFN_vkDestroySwapchainKHR destroy_swapchain = nullptr;
    PFN_vkQueueSubmit queue_submit = nullptr;
    PFN_vkQueuePresentKHR queue_present = nullptr;
    uint32_t graphics_family = UINT32_MAX;
    VkCommandPool command_pool = VK_NULL_HANDLE;
    std::unordered_map<VkSwapchainKHR, SwapchainResources> swapchains;
};

struct QueueInfo {
    VkDevice device = VK_NULL_HANDLE;
    uint32_t family = UINT32_MAX;
};

std::mutex g_mutex;
std::unordered_map<VkInstance, InstanceState> g_instances;
std::unordered_map<VkPhysicalDevice, VkInstance> g_physical_devices;
std::unordered_map<VkDevice, std::shared_ptr<DeviceState>> g_devices;
std::unordered_map<VkQueue, QueueInfo> g_queues;
std::string g_state_path;
int g_state_fd = -1;
SharedHudState *g_shared_state = nullptr;
uint32_t g_state_open_attempts = 0;
std::atomic<bool> g_logged_instance{false};
std::atomic<bool> g_logged_present{false};
std::atomic<bool> g_logged_swapchain{false};
std::atomic<bool> g_logged_missing_state_path{false};
std::atomic<bool> g_logged_state_open_failure{false};
std::atomic<bool> g_logged_resources{false};
std::atomic<bool> g_logged_draw{false};
std::atomic<bool> g_logged_present_bypass{false};

void log_message(const char *message) {
    std::fprintf(stderr, "[FEYORA HUD renderer] %s\n", message);
}

VkLayerInstanceCreateInfo *find_instance_link(const VkInstanceCreateInfo *info) {
    auto *chain = reinterpret_cast<VkLayerInstanceCreateInfo *>(
        const_cast<void *>(info->pNext));
    while (chain) {
        if (chain->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO &&
            chain->function == VK_LAYER_LINK_INFO) {
            return chain;
        }
        chain = reinterpret_cast<VkLayerInstanceCreateInfo *>(
            const_cast<void *>(chain->pNext));
    }
    return nullptr;
}

VkLayerDeviceCreateInfo *find_device_link(const VkDeviceCreateInfo *info) {
    auto *chain = reinterpret_cast<VkLayerDeviceCreateInfo *>(
        const_cast<void *>(info->pNext));
    while (chain) {
        if (chain->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO &&
            chain->function == VK_LAYER_LINK_INFO) {
            return chain;
        }
        chain = reinterpret_cast<VkLayerDeviceCreateInfo *>(
            const_cast<void *>(chain->pNext));
    }
    return nullptr;
}

std::shared_ptr<DeviceState> device_state(VkDevice device) {
    std::lock_guard<std::mutex> lock(g_mutex);
    const auto found = g_devices.find(device);
    return found == g_devices.end() ? nullptr : found->second;
}

bool read_shared_state(uint32_t *visible, uint32_t *selected) {
    std::lock_guard<std::mutex> lock(g_mutex);
    if (g_state_path.empty()) {
        const char *path = std::getenv("FEYORA_HUD_STATE_PATH");
        if (path && path[0] != '\0') {
            g_state_path = path;
        } else if (!g_logged_missing_state_path.exchange(true)) {
            log_message("FEYORA_HUD_STATE_PATH is not set.");
        }
    }
    if (!g_shared_state && !g_state_path.empty()) {
        if (++g_state_open_attempts >= 6) {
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
                        log_message("Connected to FEYORA HUD state.");
                    } else {
                        if (!g_logged_state_open_failure.exchange(true)) {
                            std::fprintf(stderr,
                                         "[FEYORA HUD renderer] Could not map HUD state: %s\n",
                                         std::strerror(errno));
                        }
                        close(fd);
                    }
                } else {
                    if (!g_logged_state_open_failure.exchange(true)) {
                        log_message("HUD state file is unavailable or too small.");
                    }
                    close(fd);
                }
            } else if (!g_logged_state_open_failure.exchange(true)) {
                std::fprintf(stderr,
                             "[FEYORA HUD renderer] Could not open HUD state: %s\n",
                             std::strerror(errno));
            }
        }
    }
    if (!g_shared_state) {
        return false;
    }
    if (__atomic_load_n(&g_shared_state->magic, __ATOMIC_RELAXED) != kHudMagic) {
        return false;
    }
    *visible = __atomic_load_n(&g_shared_state->visible, __ATOMIC_RELAXED);
    *selected = __atomic_load_n(&g_shared_state->selected, __ATOMIC_RELAXED);
    return true;
}

VkClearColorValue color(float red, float green, float blue, float alpha = 1.0f) {
    VkClearColorValue result{};
    result.float32[0] = red;
    result.float32[1] = green;
    result.float32[2] = blue;
    result.float32[3] = alpha;
    return result;
}

void append_rect(std::vector<VkClearRect> &rectangles, int x, int y, int width,
                 int height, VkExtent2D extent) {
    const int left = std::clamp(x, 0, static_cast<int>(extent.width));
    const int top = std::clamp(y, 0, static_cast<int>(extent.height));
    const int right = std::clamp(x + width, 0, static_cast<int>(extent.width));
    const int bottom = std::clamp(y + height, 0, static_cast<int>(extent.height));
    if (right <= left || bottom <= top) {
        return;
    }
    VkClearRect rect{};
    rect.rect.offset = {left, top};
    rect.rect.extent = {static_cast<uint32_t>(right - left),
                        static_cast<uint32_t>(bottom - top)};
    rect.baseArrayLayer = 0;
    rect.layerCount = 1;
    rectangles.push_back(rect);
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

void append_text(std::vector<VkClearRect> &rectangles, const char *text, int x,
                 int y, int scale, VkExtent2D extent) {
    int cursor = 0;
    for (const char *character = text; *character; ++character) {
        const auto rows = glyph(*character);
        for (int row = 0; row < 7; ++row) {
            int column = 0;
            while (column < 5) {
                while (column < 5 &&
                       !(rows[row] & (1u << (4 - column)))) {
                    ++column;
                }
                const int start = column;
                while (column < 5 && (rows[row] & (1u << (4 - column)))) {
                    ++column;
                }
                if (column > start) {
                    append_rect(rectangles, x + (cursor + start) * scale,
                                y + row * scale, (column - start) * scale,
                                scale, extent);
                }
            }
        }
        cursor += 6;
    }
}

void clear_rectangles(DeviceState &device, VkCommandBuffer command_buffer,
                      VkClearColorValue clear_color,
                      const std::vector<VkClearRect> &rectangles) {
    if (rectangles.empty()) {
        return;
    }
    VkClearAttachment attachment{};
    attachment.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
    attachment.colorAttachment = 0;
    attachment.clearValue.color = clear_color;
    device.cmd_clear_attachments(command_buffer, 1, &attachment,
                                 static_cast<uint32_t>(rectangles.size()),
                                 rectangles.data());
}

void draw_hud(DeviceState &device, VkCommandBuffer command_buffer,
              VkExtent2D extent, uint32_t selected) {
    const int panel_width = std::min(1200, static_cast<int>(extent.width) - 80);
    const int panel_height = std::min(360, static_cast<int>(extent.height) - 80);
    if (panel_width < 520 || panel_height < 330) {
        return;
    }
    const int panel_x = (static_cast<int>(extent.width) - panel_width) / 2;
    const int panel_y = static_cast<int>(extent.height) - panel_height - 60;

    std::vector<VkClearRect> panel_rectangles;
    append_rect(panel_rectangles, panel_x, panel_y, panel_width, panel_height,
                extent);
    clear_rectangles(device, command_buffer, color(0.012f, 0.020f, 0.028f),
                    panel_rectangles);

    std::vector<VkClearRect> accent_rectangles;
    append_rect(accent_rectangles, panel_x, panel_y, panel_width, 10, extent);
    append_rect(accent_rectangles, panel_x + 24, panel_y + 76,
                panel_width - 48, 4, extent);
    clear_rectangles(device, command_buffer, color(0.72f, 0.96f, 0.20f),
                    accent_rectangles);

    constexpr int gap = 12;
    const int button_width = (panel_width - 48 - gap * 3) / 4;
    const int button_y = panel_y + 135;
    const int button_height = 150;
    const char *labels[] = {"VOL-", "MUTE", "VOL+", "RESUME"};
    std::vector<VkClearRect> button_rectangles;
    std::vector<VkClearRect> selected_rectangles;
    std::vector<VkClearRect> text_rectangles;
    std::vector<VkClearRect> selected_text_rectangles;
    for (uint32_t index = 0; index < 4; ++index) {
        const int button_x = panel_x + 24 + static_cast<int>(index) *
            (button_width + gap);
        auto &target = index == selected ? selected_rectangles : button_rectangles;
        append_rect(target, button_x, button_y, button_width, button_height,
                    extent);
        const int scale = 4;
        const int text_width =
            (static_cast<int>(std::strlen(labels[index])) * 6 - 1) * scale;
        append_text(index == selected ? selected_text_rectangles : text_rectangles,
                    labels[index],
                    button_x + (button_width - text_width) / 2,
                    button_y + (button_height - 7 * scale) / 2, scale, extent);
    }
    clear_rectangles(device, command_buffer, color(0.12f, 0.18f, 0.21f),
                    button_rectangles);
    clear_rectangles(device, command_buffer, color(0.72f, 0.96f, 0.20f),
                    selected_rectangles);

    append_text(text_rectangles, "FEYORA CONTROL CENTER", panel_x + 24,
                panel_y + 27, 3, extent);
    append_text(text_rectangles, "GUIDE CLOSE  A SELECT  DPAD MOVE",
                panel_x + 24, panel_y + 91, 2, extent);
    clear_rectangles(device, command_buffer, color(0.93f, 0.94f, 1.0f),
                    text_rectangles);
    clear_rectangles(device, command_buffer, color(0.025f, 0.035f, 0.025f),
                    selected_text_rectangles);
}

void destroy_swapchain_resources(DeviceState &device,
                                 SwapchainResources &resources) {
    for (VkSemaphore semaphore : resources.present_semaphores) {
        device.destroy_semaphore(device.device, semaphore, nullptr);
    }
    for (VkFramebuffer framebuffer : resources.framebuffers) {
        device.destroy_framebuffer(device.device, framebuffer, nullptr);
    }
    if (!resources.command_buffers.empty() && device.command_pool) {
        device.free_command_buffers(
            device.device, device.command_pool,
            static_cast<uint32_t>(resources.command_buffers.size()),
            resources.command_buffers.data());
    }
    for (VkImageView view : resources.image_views) {
        device.destroy_image_view(device.device, view, nullptr);
    }
    if (resources.render_pass) {
        device.destroy_render_pass(device.device, resources.render_pass, nullptr);
    }
    resources = {};
}

bool create_swapchain_resources(DeviceState &device, VkSwapchainKHR swapchain,
                                const VkSwapchainCreateInfoKHR &create_info,
                                SwapchainResources *resources) {
    if (!(create_info.imageUsage & VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)) {
        log_message("Swapchain skipped: COLOR_ATTACHMENT usage is unavailable.");
        return false;
    }
    if (device.graphics_family == UINT32_MAX || !device.command_pool) {
        log_message("Swapchain skipped: no graphics queue/command pool available.");
        return false;
    }
    if (
        !device.get_swapchain_images || !device.create_render_pass ||
        !device.destroy_render_pass || !device.create_image_view ||
        !device.destroy_image_view || !device.create_framebuffer ||
        !device.destroy_framebuffer || !device.create_semaphore ||
        !device.destroy_semaphore || !device.allocate_command_buffers ||
        !device.free_command_buffers) {
        log_message("Swapchain skipped: required Vulkan device entry point is missing.");
        return false;
    }
    resources->format = create_info.imageFormat;
    resources->extent = create_info.imageExtent;

    uint32_t image_count = 0;
    if (device.get_swapchain_images(device.device, swapchain, &image_count,
                                    nullptr) != VK_SUCCESS ||
        image_count == 0) {
        return false;
    }
    resources->images.resize(image_count);
    if (device.get_swapchain_images(device.device, swapchain, &image_count,
                                    resources->images.data()) != VK_SUCCESS) {
        resources->images.clear();
        return false;
    }
    resources->images.resize(image_count);

    VkAttachmentDescription attachment{};
    attachment.format = resources->format;
    attachment.samples = VK_SAMPLE_COUNT_1_BIT;
    attachment.loadOp = VK_ATTACHMENT_LOAD_OP_LOAD;
    attachment.storeOp = VK_ATTACHMENT_STORE_OP_STORE;
    attachment.stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE;
    attachment.stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE;
    attachment.initialLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;
    attachment.finalLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR;

    VkAttachmentReference color_reference{};
    color_reference.attachment = 0;
    color_reference.layout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;

    VkSubpassDescription subpass{};
    subpass.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS;
    subpass.colorAttachmentCount = 1;
    subpass.pColorAttachments = &color_reference;

    VkSubpassDependency dependency{};
    dependency.srcSubpass = VK_SUBPASS_EXTERNAL;
    dependency.dstSubpass = 0;
    dependency.srcStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT;
    dependency.dstStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT;
    dependency.srcAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT;
    dependency.dstAccessMask = VK_ACCESS_COLOR_ATTACHMENT_READ_BIT |
                               VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT;
    dependency.dependencyFlags = VK_DEPENDENCY_BY_REGION_BIT;

    VkRenderPassCreateInfo render_pass_info{};
    render_pass_info.sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO;
    render_pass_info.attachmentCount = 1;
    render_pass_info.pAttachments = &attachment;
    render_pass_info.subpassCount = 1;
    render_pass_info.pSubpasses = &subpass;
    render_pass_info.dependencyCount = 1;
    render_pass_info.pDependencies = &dependency;
    if (device.create_render_pass(device.device, &render_pass_info, nullptr,
                                  &resources->render_pass) != VK_SUCCESS) {
        return false;
    }

    resources->image_views.reserve(image_count);
    resources->framebuffers.reserve(image_count);
    resources->present_semaphores.reserve(image_count);
    for (VkImage image : resources->images) {
        VkImageViewCreateInfo view_info{};
        view_info.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO;
        view_info.image = image;
        view_info.viewType = VK_IMAGE_VIEW_TYPE_2D;
        view_info.format = resources->format;
        view_info.components = {
            VK_COMPONENT_SWIZZLE_IDENTITY, VK_COMPONENT_SWIZZLE_IDENTITY,
            VK_COMPONENT_SWIZZLE_IDENTITY, VK_COMPONENT_SWIZZLE_IDENTITY};
        view_info.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        VkImageView view = VK_NULL_HANDLE;
        if (device.create_image_view(device.device, &view_info, nullptr, &view) !=
            VK_SUCCESS) {
            return false;
        }
        resources->image_views.push_back(view);

        VkFramebufferCreateInfo framebuffer_info{};
        framebuffer_info.sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO;
        framebuffer_info.renderPass = resources->render_pass;
        framebuffer_info.attachmentCount = 1;
        framebuffer_info.pAttachments = &view;
        framebuffer_info.width = resources->extent.width;
        framebuffer_info.height = resources->extent.height;
        framebuffer_info.layers = 1;
        VkFramebuffer framebuffer = VK_NULL_HANDLE;
        if (device.create_framebuffer(device.device, &framebuffer_info, nullptr,
                                      &framebuffer) != VK_SUCCESS) {
            return false;
        }
        resources->framebuffers.push_back(framebuffer);

        VkSemaphoreCreateInfo semaphore_info{};
        semaphore_info.sType = VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO;
        VkSemaphore semaphore = VK_NULL_HANDLE;
        if (device.create_semaphore(device.device, &semaphore_info, nullptr,
                                    &semaphore) != VK_SUCCESS) {
            return false;
        }
        resources->present_semaphores.push_back(semaphore);
    }

    std::vector<VkCommandBuffer> command_buffers(image_count);
    VkCommandBufferAllocateInfo allocate_info{};
    allocate_info.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    allocate_info.commandPool = device.command_pool;
    allocate_info.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    allocate_info.commandBufferCount = image_count;
    if (device.allocate_command_buffers(device.device, &allocate_info,
                                        command_buffers.data()) != VK_SUCCESS) {
        return false;
    }
    resources->command_buffers = std::move(command_buffers);
    return true;
}

bool record_overlay(DeviceState &device, SwapchainResources &resources,
                    uint32_t image_index, uint32_t selected) {
    if (image_index >= resources.command_buffers.size()) {
        return false;
    }
    VkCommandBuffer command_buffer = resources.command_buffers[image_index];
    if (device.reset_command_buffer(command_buffer, 0) != VK_SUCCESS) {
        return false;
    }
    VkCommandBufferBeginInfo begin_info{};
    begin_info.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
    begin_info.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    if (device.begin_command_buffer(command_buffer, &begin_info) != VK_SUCCESS) {
        return false;
    }

    VkRenderPassBeginInfo render_pass_info{};
    render_pass_info.sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO;
    render_pass_info.renderPass = resources.render_pass;
    render_pass_info.framebuffer = resources.framebuffers[image_index];
    render_pass_info.renderArea = {{0, 0}, resources.extent};
    device.cmd_begin_render_pass(command_buffer, &render_pass_info,
                                 VK_SUBPASS_CONTENTS_INLINE);
    draw_hud(device, command_buffer, resources.extent, selected % 4);
    device.cmd_end_render_pass(command_buffer);
    return device.end_command_buffer(command_buffer) == VK_SUCCESS;
}

} // namespace

extern "C" {

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetDeviceProcAddr(
    VkDevice device, const char *name);
VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetInstanceProcAddr(
    VkInstance instance, const char *name);

VKAPI_ATTR VkResult VKAPI_CALL vkNegotiateLoaderLayerInterfaceVersion(
    VkNegotiateLayerInterface *version) {
    if (!version || version->sType != LAYER_NEGOTIATE_INTERFACE_STRUCT) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    version->loaderLayerInterfaceVersion =
        std::min(version->loaderLayerInterfaceVersion, uint32_t{2});
    version->pfnGetInstanceProcAddr = vkGetInstanceProcAddr;
    version->pfnGetDeviceProcAddr = vkGetDeviceProcAddr;
    version->pfnGetPhysicalDeviceProcAddr = nullptr;
    return VK_SUCCESS;
}

VKAPI_ATTR VkResult VKAPI_CALL vkCreateInstance(
    const VkInstanceCreateInfo *create_info,
    const VkAllocationCallbacks *allocator, VkInstance *instance) {
    if (!create_info || !instance) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    VkLayerInstanceCreateInfo *chain = find_instance_link(create_info);
    if (!chain || !chain->u.pLayerInfo) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    VkLayerInstanceLink *link = chain->u.pLayerInfo;
    PFN_vkGetInstanceProcAddr next_gipa = link->pfnNextGetInstanceProcAddr;
    auto next_create_instance =
        reinterpret_cast<PFN_vkCreateInstance>(
            next_gipa(VK_NULL_HANDLE, "vkCreateInstance"));
    if (!next_create_instance) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    chain->u.pLayerInfo = link->pNext;
    const VkResult result = next_create_instance(create_info, allocator, instance);
    if (result != VK_SUCCESS) {
        return result;
    }

    InstanceState state{};
    state.next_gipa = next_gipa;
    state.next_gdpa = reinterpret_cast<PFN_vkGetDeviceProcAddr>(
        next_gipa(*instance, "vkGetDeviceProcAddr"));
    state.enumerate_physical_devices =
        reinterpret_cast<PFN_vkEnumeratePhysicalDevices>(
            next_gipa(*instance, "vkEnumeratePhysicalDevices"));
    state.get_queue_family_properties =
        reinterpret_cast<PFN_vkGetPhysicalDeviceQueueFamilyProperties>(
            next_gipa(*instance, "vkGetPhysicalDeviceQueueFamilyProperties"));
    state.get_surface_capabilities =
        reinterpret_cast<PFN_vkGetPhysicalDeviceSurfaceCapabilitiesKHR>(
            next_gipa(*instance, "vkGetPhysicalDeviceSurfaceCapabilitiesKHR"));
    state.create_device = reinterpret_cast<PFN_vkCreateDevice>(
        next_gipa(*instance, "vkCreateDevice"));
    state.destroy_instance = reinterpret_cast<PFN_vkDestroyInstance>(
        next_gipa(*instance, "vkDestroyInstance"));
    {
        std::lock_guard<std::mutex> lock(g_mutex);
        g_instances[*instance] = state;
    }
    if (!g_logged_instance.exchange(true)) {
        log_message("Vulkan layer initialized.");
    }
    return VK_SUCCESS;
}

VKAPI_ATTR void VKAPI_CALL vkDestroyInstance(
    VkInstance instance, const VkAllocationCallbacks *allocator) {
    PFN_vkDestroyInstance destroy = nullptr;
    {
        std::lock_guard<std::mutex> lock(g_mutex);
        const auto found = g_instances.find(instance);
        if (found != g_instances.end()) {
            destroy = found->second.destroy_instance;
            g_instances.erase(found);
        }
        for (auto it = g_physical_devices.begin();
             it != g_physical_devices.end();) {
            if (it->second == instance) {
                it = g_physical_devices.erase(it);
            } else {
                ++it;
            }
        }
    }
    if (destroy) {
        destroy(instance, allocator);
    }
}

VKAPI_ATTR VkResult VKAPI_CALL vkEnumeratePhysicalDevices(
    VkInstance instance, uint32_t *count, VkPhysicalDevice *devices) {
    auto state = [&]() -> InstanceState {
        std::lock_guard<std::mutex> lock(g_mutex);
        const auto found = g_instances.find(instance);
        return found == g_instances.end() ? InstanceState{} : found->second;
    }();
    if (!state.enumerate_physical_devices) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    const VkResult result =
        state.enumerate_physical_devices(instance, count, devices);
    if (result == VK_SUCCESS && devices && count) {
        std::lock_guard<std::mutex> lock(g_mutex);
        for (uint32_t index = 0; index < *count; ++index) {
            g_physical_devices[devices[index]] = instance;
        }
    }
    return result;
}

VKAPI_ATTR VkResult VKAPI_CALL vkCreateDevice(
    VkPhysicalDevice physical_device, const VkDeviceCreateInfo *create_info,
    const VkAllocationCallbacks *allocator, VkDevice *device) {
    if (!create_info || !device) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    VkInstance instance = VK_NULL_HANDLE;
    InstanceState instance_info{};
    {
        std::lock_guard<std::mutex> lock(g_mutex);
        const auto physical = g_physical_devices.find(physical_device);
        if (physical == g_physical_devices.end()) {
            return VK_ERROR_INITIALIZATION_FAILED;
        }
        instance = physical->second;
        const auto found = g_instances.find(instance);
        if (found == g_instances.end()) {
            return VK_ERROR_INITIALIZATION_FAILED;
        }
        instance_info = found->second;
    }
    VkLayerDeviceCreateInfo *chain = find_device_link(create_info);
    if (!chain || !chain->u.pLayerInfo) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    VkLayerDeviceLink *link = chain->u.pLayerInfo;
    auto next_create_device =
        reinterpret_cast<PFN_vkCreateDevice>(
            link->pfnNextGetInstanceProcAddr(instance, "vkCreateDevice"));
    if (!next_create_device) {
        next_create_device = instance_info.create_device;
    }
    if (!next_create_device) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }

    uint32_t graphics_family = UINT32_MAX;
    if (instance_info.get_queue_family_properties) {
        uint32_t family_count = 0;
        instance_info.get_queue_family_properties(physical_device, &family_count,
                                                  nullptr);
        std::vector<VkQueueFamilyProperties> families(family_count);
        instance_info.get_queue_family_properties(physical_device, &family_count,
                                                  families.data());
        for (uint32_t family = 0; family < family_count; ++family) {
            const bool requested = create_info->pQueueCreateInfos &&
                std::any_of(
                    create_info->pQueueCreateInfos,
                    create_info->pQueueCreateInfos +
                        create_info->queueCreateInfoCount,
                    [family](const VkDeviceQueueCreateInfo &queue_info) {
                        return queue_info.queueFamilyIndex == family &&
                               queue_info.queueCount > 0;
                    });
            if (requested && (families[family].queueFlags & VK_QUEUE_GRAPHICS_BIT)) {
                graphics_family = family;
                break;
            }
        }
    }

    chain->u.pLayerInfo = link->pNext;
    const VkResult result =
        next_create_device(physical_device, create_info, allocator, device);
    if (result != VK_SUCCESS) {
        return result;
    }

    auto state = std::make_shared<DeviceState>();
    state->device = *device;
    state->physical_device = physical_device;
    state->next_gdpa = link->pfnNextGetDeviceProcAddr;
    state->get_surface_capabilities = instance_info.get_surface_capabilities;
    state->graphics_family = graphics_family;
#define LOAD_DEVICE_FUNCTION(member, name)                                      \
    state->member = reinterpret_cast<decltype(state->member)>(                  \
        state->next_gdpa(*device, name))
    LOAD_DEVICE_FUNCTION(destroy_device, "vkDestroyDevice");
    LOAD_DEVICE_FUNCTION(create_command_pool, "vkCreateCommandPool");
    LOAD_DEVICE_FUNCTION(destroy_command_pool, "vkDestroyCommandPool");
    LOAD_DEVICE_FUNCTION(allocate_command_buffers, "vkAllocateCommandBuffers");
    LOAD_DEVICE_FUNCTION(free_command_buffers, "vkFreeCommandBuffers");
    LOAD_DEVICE_FUNCTION(reset_command_buffer, "vkResetCommandBuffer");
    LOAD_DEVICE_FUNCTION(begin_command_buffer, "vkBeginCommandBuffer");
    LOAD_DEVICE_FUNCTION(end_command_buffer, "vkEndCommandBuffer");
    LOAD_DEVICE_FUNCTION(cmd_begin_render_pass, "vkCmdBeginRenderPass");
    LOAD_DEVICE_FUNCTION(cmd_clear_attachments, "vkCmdClearAttachments");
    LOAD_DEVICE_FUNCTION(cmd_end_render_pass, "vkCmdEndRenderPass");
    LOAD_DEVICE_FUNCTION(create_render_pass, "vkCreateRenderPass");
    LOAD_DEVICE_FUNCTION(destroy_render_pass, "vkDestroyRenderPass");
    LOAD_DEVICE_FUNCTION(create_image_view, "vkCreateImageView");
    LOAD_DEVICE_FUNCTION(destroy_image_view, "vkDestroyImageView");
    LOAD_DEVICE_FUNCTION(create_framebuffer, "vkCreateFramebuffer");
    LOAD_DEVICE_FUNCTION(destroy_framebuffer, "vkDestroyFramebuffer");
    LOAD_DEVICE_FUNCTION(create_semaphore, "vkCreateSemaphore");
    LOAD_DEVICE_FUNCTION(destroy_semaphore, "vkDestroySemaphore");
    LOAD_DEVICE_FUNCTION(get_swapchain_images, "vkGetSwapchainImagesKHR");
    LOAD_DEVICE_FUNCTION(create_swapchain, "vkCreateSwapchainKHR");
    LOAD_DEVICE_FUNCTION(destroy_swapchain, "vkDestroySwapchainKHR");
    LOAD_DEVICE_FUNCTION(queue_submit, "vkQueueSubmit");
    LOAD_DEVICE_FUNCTION(queue_present, "vkQueuePresentKHR");
#undef LOAD_DEVICE_FUNCTION

    if (state->graphics_family != UINT32_MAX && state->create_command_pool) {
        VkCommandPoolCreateInfo pool_info{};
        pool_info.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
        pool_info.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
        pool_info.queueFamilyIndex = state->graphics_family;
        state->create_command_pool(*device, &pool_info, nullptr,
                                   &state->command_pool);
    }
    {
        std::lock_guard<std::mutex> lock(g_mutex);
        g_devices[*device] = state;
    }
    return VK_SUCCESS;
}

VKAPI_ATTR void VKAPI_CALL vkDestroyDevice(
    VkDevice device, const VkAllocationCallbacks *allocator) {
    auto state = device_state(device);
    if (!state) {
        return;
    }
    for (auto &entry : state->swapchains) {
        destroy_swapchain_resources(*state, entry.second);
    }
    state->swapchains.clear();
    if (state->command_pool && state->destroy_command_pool) {
        state->destroy_command_pool(device, state->command_pool, nullptr);
    }
    if (state->destroy_device) {
        state->destroy_device(device, allocator);
    }
    std::lock_guard<std::mutex> lock(g_mutex);
    g_devices.erase(device);
    for (auto it = g_queues.begin(); it != g_queues.end();) {
        if (it->second.device == device) {
            it = g_queues.erase(it);
        } else {
            ++it;
        }
    }
}

VKAPI_ATTR void VKAPI_CALL vkGetDeviceQueue(
    VkDevice device, uint32_t family, uint32_t index, VkQueue *queue) {
    auto state = device_state(device);
    if (!state) {
        return;
    }
    auto next = reinterpret_cast<PFN_vkGetDeviceQueue>(
        state->next_gdpa(device, "vkGetDeviceQueue"));
    if (!next) {
        return;
    }
    next(device, family, index, queue);
    if (queue && *queue) {
        std::lock_guard<std::mutex> lock(g_mutex);
        g_queues[*queue] = {device, family};
    }
}

VKAPI_ATTR void VKAPI_CALL vkGetDeviceQueue2(
    VkDevice device, const VkDeviceQueueInfo2 *queue_info, VkQueue *queue) {
    auto state = device_state(device);
    if (!state) {
        return;
    }
    auto next = reinterpret_cast<PFN_vkGetDeviceQueue2>(
        state->next_gdpa(device, "vkGetDeviceQueue2"));
    if (!next) {
        return;
    }
    next(device, queue_info, queue);
    if (queue && *queue && queue_info) {
        std::lock_guard<std::mutex> lock(g_mutex);
        g_queues[*queue] = {device, queue_info->queueFamilyIndex};
    }
}

VKAPI_ATTR VkResult VKAPI_CALL vkCreateSwapchainKHR(
    VkDevice device, const VkSwapchainCreateInfoKHR *create_info,
    const VkAllocationCallbacks *allocator, VkSwapchainKHR *swapchain) {
    auto state = device_state(device);
    if (!state || !state->create_swapchain) {
        return VK_ERROR_INITIALIZATION_FAILED;
    }
    VkSwapchainCreateInfoKHR adjusted_info{};
    const VkSwapchainCreateInfoKHR *effective_info = create_info;
    if (create_info &&
        !(create_info->imageUsage & VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT) &&
        state->get_surface_capabilities) {
        VkSurfaceCapabilitiesKHR capabilities{};
        const VkResult capabilities_result = state->get_surface_capabilities(
            state->physical_device, create_info->surface, &capabilities);
        if (capabilities_result == VK_SUCCESS &&
            (capabilities.supportedUsageFlags &
             VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)) {
            adjusted_info = *create_info;
            adjusted_info.imageUsage |= VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;
            effective_info = &adjusted_info;
            log_message("Adding COLOR_ATTACHMENT usage to the supported swapchain.");
        } else if (capabilities_result == VK_SUCCESS) {
            log_message("HUD unavailable: surface does not support COLOR_ATTACHMENT usage.");
        } else {
            log_message("HUD unavailable: could not query surface usage capabilities.");
        }
    }
    const VkResult result =
        state->create_swapchain(device, effective_info, allocator, swapchain);
    if (result != VK_SUCCESS || !effective_info || !swapchain) {
        return result;
    }
    if (!g_logged_swapchain.exchange(true)) {
        std::fprintf(stderr,
                     "[FEYORA HUD renderer] Swapchain observed: %ux%u usage=0x%x format=%d\n",
                     effective_info->imageExtent.width,
                     effective_info->imageExtent.height,
                     effective_info->imageUsage,
                     static_cast<int>(effective_info->imageFormat));
    }
    SwapchainResources resources{};
    if (!create_swapchain_resources(*state, *swapchain, *effective_info,
                                    &resources)) {
        destroy_swapchain_resources(*state, resources);
        log_message("Could not create swapchain overlay resources.");
        return result;
    }
    state->swapchains[*swapchain] = std::move(resources);
    if (!g_logged_resources.exchange(true)) {
        log_message("Created overlay resources for the game swapchain.");
    }
    return result;
}

VKAPI_ATTR void VKAPI_CALL vkDestroySwapchainKHR(
    VkDevice device, VkSwapchainKHR swapchain,
    const VkAllocationCallbacks *allocator) {
    auto state = device_state(device);
    if (!state) {
        return;
    }
    const auto found = state->swapchains.find(swapchain);
    if (found != state->swapchains.end()) {
        destroy_swapchain_resources(*state, found->second);
        state->swapchains.erase(found);
    }
    if (state->destroy_swapchain) {
        state->destroy_swapchain(device, swapchain, allocator);
    }
}

VKAPI_ATTR VkResult VKAPI_CALL vkQueuePresentKHR(
    VkQueue queue, const VkPresentInfoKHR *present_info) {
    if (!g_logged_present.exchange(true)) {
        log_message("Intercepted Vulkan queue present.");
    }
    QueueInfo queue_info{};
    {
        std::lock_guard<std::mutex> lock(g_mutex);
        const auto found = g_queues.find(queue);
        if (found == g_queues.end()) {
            return VK_ERROR_INITIALIZATION_FAILED;
        }
        queue_info = found->second;
    }
    auto state = device_state(queue_info.device);
    if (!state || !state->queue_present || !present_info ||
        queue_info.family != state->graphics_family ||
        present_info->swapchainCount != 1) {
        if (state && !g_logged_present_bypass.exchange(true)) {
            std::fprintf(stderr,
                         "[FEYORA HUD renderer] Present bypass: queue family=%u graphics family=%u swapchain count=%u\n",
                         queue_info.family, state->graphics_family,
                         present_info ? present_info->swapchainCount : 0);
        }
        return state && state->queue_present
            ? state->queue_present(queue, present_info)
            : VK_ERROR_INITIALIZATION_FAILED;
    }
    auto swapchain = state->swapchains.find(present_info->pSwapchains[0]);
    if (swapchain == state->swapchains.end() ||
        present_info->pImageIndices[0] >=
            swapchain->second.command_buffers.size()) {
        if (swapchain == state->swapchains.end()) {
            log_message("Present bypassed: no overlay resources for this swapchain.");
        }
        return state->queue_present(queue, present_info);
    }

    uint32_t visible = 0;
    uint32_t selected = 0;
    if (!read_shared_state(&visible, &selected)) {
        return state->queue_present(queue, present_info);
    }
    __atomic_store_n(&g_shared_state->rendered, 0, __ATOMIC_RELEASE);
    if (!visible) {
        return state->queue_present(queue, present_info);
    }
    auto &resources = swapchain->second;
    const uint32_t image_index = present_info->pImageIndices[0];
    if (!record_overlay(*state, resources, image_index, selected)) {
        return state->queue_present(queue, present_info);
    }

    std::vector<VkPipelineStageFlags> wait_stages(
        present_info->waitSemaphoreCount,
        VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
    const VkSemaphore overlay_semaphore =
        resources.present_semaphores[image_index];
    VkSubmitInfo submit{};
    submit.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
    submit.waitSemaphoreCount = present_info->waitSemaphoreCount;
    submit.pWaitSemaphores = present_info->pWaitSemaphores;
    submit.pWaitDstStageMask =
        wait_stages.empty() ? nullptr : wait_stages.data();
    submit.commandBufferCount = 1;
    submit.pCommandBuffers = &resources.command_buffers[image_index];
    submit.signalSemaphoreCount = 1;
    submit.pSignalSemaphores = &overlay_semaphore;
    if (state->queue_submit(queue, 1, &submit, VK_NULL_HANDLE) != VK_SUCCESS) {
        return state->queue_present(queue, present_info);
    }
    if (!g_logged_draw.exchange(true)) {
        log_message("Rendering the FEYORA HUD into the game swapchain.");
    }
    VkPresentInfoKHR overlay_present = *present_info;
    overlay_present.waitSemaphoreCount = 1;
    overlay_present.pWaitSemaphores = &overlay_semaphore;
    const VkResult result = state->queue_present(queue, &overlay_present);
    if (result == VK_SUCCESS || result == VK_SUBOPTIMAL_KHR) {
        __atomic_store_n(&g_shared_state->rendered, 1, __ATOMIC_RELEASE);
    }
    return result;
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetDeviceProcAddr(
    VkDevice device, const char *name) {
    if (!name) {
        return nullptr;
    }
#define RETURN_DEVICE_FUNCTION(function_name)                                   \
    if (std::strcmp(name, #function_name) == 0) {                               \
        return reinterpret_cast<PFN_vkVoidFunction>(function_name);             \
    }
    RETURN_DEVICE_FUNCTION(vkGetDeviceProcAddr);
    RETURN_DEVICE_FUNCTION(vkDestroyDevice);
    RETURN_DEVICE_FUNCTION(vkGetDeviceQueue);
    RETURN_DEVICE_FUNCTION(vkGetDeviceQueue2);
    RETURN_DEVICE_FUNCTION(vkCreateSwapchainKHR);
    RETURN_DEVICE_FUNCTION(vkDestroySwapchainKHR);
    RETURN_DEVICE_FUNCTION(vkQueuePresentKHR);
#undef RETURN_DEVICE_FUNCTION
    auto state = device_state(device);
    return state ? state->next_gdpa(device, name) : nullptr;
}

VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL vkGetInstanceProcAddr(
    VkInstance instance, const char *name) {
    if (!name) {
        return nullptr;
    }
#define RETURN_INSTANCE_FUNCTION(function_name)                                \
    if (std::strcmp(name, #function_name) == 0) {                              \
        return reinterpret_cast<PFN_vkVoidFunction>(function_name);            \
    }
    RETURN_INSTANCE_FUNCTION(vkGetInstanceProcAddr);
    RETURN_INSTANCE_FUNCTION(vkGetDeviceProcAddr);
    RETURN_INSTANCE_FUNCTION(vkCreateInstance);
    RETURN_INSTANCE_FUNCTION(vkDestroyInstance);
    RETURN_INSTANCE_FUNCTION(vkEnumeratePhysicalDevices);
    RETURN_INSTANCE_FUNCTION(vkCreateDevice);
    RETURN_INSTANCE_FUNCTION(vkDestroyDevice);
    RETURN_INSTANCE_FUNCTION(vkGetDeviceQueue);
    RETURN_INSTANCE_FUNCTION(vkGetDeviceQueue2);
    RETURN_INSTANCE_FUNCTION(vkCreateSwapchainKHR);
    RETURN_INSTANCE_FUNCTION(vkDestroySwapchainKHR);
    RETURN_INSTANCE_FUNCTION(vkQueuePresentKHR);
#undef RETURN_INSTANCE_FUNCTION
    std::lock_guard<std::mutex> lock(g_mutex);
    const auto found = g_instances.find(instance);
    return found != g_instances.end()
        ? found->second.next_gipa(instance, name)
        : nullptr;
}

} // extern "C"
