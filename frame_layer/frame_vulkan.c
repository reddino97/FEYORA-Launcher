/* L'HUD di FEYORA dentro i fotogrammi dei giochi Vulkan, quindi anche di quasi tutti quelli
 * Windows aperti con Proton (DXVK e VKD3D).
 *
 * E' un layer implicito: il loader Vulkan lo carica da solo, ma si toglie di mezzo se il
 * processo non e' un gioco o se FEYORA non e' aperto (vkNegotiateLoaderLayerInterfaceVersion).
 * Prima di ogni vkQueuePresentKHR incolla sul fotogramma le immagini disegnate da FEYORA.
 * Finche' non c'e' nulla da mostrare non crea nemmeno una risorsa sulla scheda video.
 */
#include "frame_shared.h"

#define VK_NO_PROTOTYPES
#include <pthread.h>
#include <vulkan/vulkan.h>
#include <vulkan/vk_layer.h>

#include "hud_spirv.h"

#define EXPORT __attribute__((visibility("default")))
#define COUNT(list) (sizeof(list) / sizeof(*(list)))

/* Come nelle intestazioni Vulkan di Xlib e XCB, che qui richiederebbero quelle di X11. */
struct xlib_surface { VkStructureType type; const void *next; VkFlags flags; void *display;
                      unsigned long window; };
struct xcb_surface { VkStructureType type; const void *next; VkFlags flags; void *connection;
                     uint32_t window; };
typedef VkResult (VKAPI_PTR *create_surface)(VkInstance, const void *,
                                             const VkAllocationCallbacks *, VkSurfaceKHR *);

#define INSTANCE_FUNCTIONS(X) X(DestroyInstance) X(DestroySurfaceKHR) \
    X(GetPhysicalDeviceSurfaceCapabilitiesKHR) X(GetPhysicalDeviceQueueFamilyProperties) \
    X(GetPhysicalDeviceMemoryProperties) X(GetPhysicalDeviceFormatProperties)
#define DEVICE_FUNCTIONS(X) X(DestroyDevice) X(GetDeviceQueue) X(GetDeviceQueue2) \
    X(CreateSwapchainKHR) X(DestroySwapchainKHR) X(GetSwapchainImagesKHR) X(QueuePresentKHR) \
    X(QueueSubmit) X(CreateCommandPool) X(DestroyCommandPool) X(AllocateCommandBuffers) \
    X(ResetCommandBuffer) X(BeginCommandBuffer) X(EndCommandBuffer) X(CmdPipelineBarrier) \
    X(CmdCopyBufferToImage) X(CmdBeginRenderPass) X(CmdEndRenderPass) X(CmdBindPipeline) \
    X(CmdBindDescriptorSets) X(CmdSetViewport) X(CmdSetScissor) X(CmdPushConstants) X(CmdDraw) \
    X(CreateRenderPass) X(DestroyRenderPass) X(CreateImageView) X(DestroyImageView) \
    X(CreateFramebuffer) X(DestroyFramebuffer) X(CreateSemaphore) X(DestroySemaphore) \
    X(CreateFence) X(DestroyFence) X(WaitForFences) X(ResetFences) X(CreateShaderModule) \
    X(DestroyShaderModule) X(CreatePipelineLayout) X(DestroyPipelineLayout) \
    X(CreateGraphicsPipelines) X(DestroyPipeline) X(CreateDescriptorSetLayout) \
    X(DestroyDescriptorSetLayout) X(CreateDescriptorPool) X(DestroyDescriptorPool) \
    X(AllocateDescriptorSets) X(UpdateDescriptorSets) X(CreateSampler) X(DestroySampler) \
    X(CreateImage) X(DestroyImage) X(GetImageMemoryRequirements) X(BindImageMemory) \
    X(CreateBuffer) X(DestroyBuffer) X(GetBufferMemoryRequirements) X(BindBufferMemory) \
    X(AllocateMemory) X(FreeMemory) X(MapMemory)
#define MEMBER(name) PFN_vk##name name;

struct instance {
    struct instance *next;
    void *key;                  /* tabella del loader: uguale in tutti gli oggetti derivati */
    VkInstance handle;
    PFN_vkGetInstanceProcAddr get;
    create_surface xlib, xcb;
    INSTANCE_FUNCTIONS(MEMBER)
};

struct device {
    struct device *next;
    void *key;
    VkDevice handle;
    VkPhysicalDevice physical;
    struct instance *instance;
    PFN_vkGetDeviceProcAddr get;
    PFN_vkSetDeviceLoaderData set_loader_data;
    VkPhysicalDeviceMemoryProperties memory;
    DEVICE_FUNCTIONS(MEMBER)
};

struct surface { struct surface *next; VkSurfaceKHR handle; uint64_t window; };
struct queue { struct queue *next; VkQueue handle; struct device *device; uint32_t family; };

struct staging { VkBuffer buffer; VkDeviceMemory memory; void *data; VkDeviceSize size; };
struct slot {                   /* uno per immagine della swapchain */
    VkImageView view;
    VkFramebuffer framebuffer;
    VkCommandBuffer commands;
    VkFence fence;
    VkSemaphore done;
    struct staging staging[FEYORA_PLANES];
};
struct texture {
    VkImage image;
    VkDeviceMemory memory;
    VkImageView view;
    VkDescriptorSet set;
    uint32_t width, height, sequence;       /* sequence 0 = ancora vuota */
    struct feyora_image shown;
};

struct swapchain {
    struct swapchain *next;
    VkSwapchainKHR handle;
    struct device *device;
    VkFormat format;
    VkExtent2D extent;
    struct feyora_link link;
    enum { UNTRIED, READY, FAILED } state;
    uint32_t family, count;
    struct slot *slots;
    VkCommandPool pool;
    VkRenderPass pass;
    VkSampler sampler;
    VkDescriptorSetLayout set_layout;
    VkDescriptorPool sets;
    VkPipelineLayout layout;
    VkPipeline pipeline;
    struct texture textures[FEYORA_PLANES];
};

struct push { float place[4], part[2], opacity; uint32_t linear; };

/* Protegge gli elenchi. Le singole swapchain no: Vulkan vieta gia' di usarne una da due
 * thread insieme. */
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct instance *instances;
static struct device *devices;
static struct surface *surfaces;
static struct queue *queues;
static struct swapchain *swapchains;

/* Cerca, aggiunge e toglie da uno degli elenchi. */
#define FIND(list, found, test) do { pthread_mutex_lock(&lock); \
    for (found = list; found && !(test); found = found->next); \
    pthread_mutex_unlock(&lock); } while (0)
#define ADD(list, item) do { pthread_mutex_lock(&lock); (item)->next = list; list = item; \
    pthread_mutex_unlock(&lock); } while (0)
#define TAKE(list, found, test) do { pthread_mutex_lock(&lock); __typeof__(&list) at = &list; \
    while ((found = *at) && !(test)) at = &found->next; \
    if (found) { *at = found->next; } pthread_mutex_unlock(&lock); } while (0)

static void *key_of(const void *handle) { return *(void *const *)handle; }

static struct instance *instance_of(const void *handle) {
    struct instance *found;
    void *key = key_of(handle);
    FIND(instances, found, found->key == key);
    return found;
}

static struct device *device_of(const void *handle) {
    struct device *found;
    void *key = key_of(handle);
    FIND(devices, found, found->key == key);
    return found;
}

/* ------------------------------------------------------------ risorse sulla scheda video */
static uint32_t memory_type(struct device *vk, uint32_t allowed, VkMemoryPropertyFlags wanted) {
    for (uint32_t index = 0; index < vk->memory.memoryTypeCount; ++index)
        if (allowed & 1u << index &&
            (vk->memory.memoryTypes[index].propertyFlags & wanted) == wanted)
            return index;
    return UINT32_MAX;
}

static bool allocate(struct device *vk, const VkMemoryRequirements *needs,
                     VkMemoryPropertyFlags wanted, VkDeviceMemory *memory) {
    VkMemoryAllocateInfo info = {VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, NULL, needs->size,
                                 memory_type(vk, needs->memoryTypeBits, wanted)};
    return info.memoryTypeIndex != UINT32_MAX &&
           vk->AllocateMemory(vk->handle, &info, NULL, memory) == VK_SUCCESS;
}

static bool make_texture(struct swapchain *chain, unsigned index) {
    struct device *vk = chain->device;
    struct texture *texture = &chain->textures[index];
    texture->width = feyora_side(chain->extent.width, index);
    texture->height = feyora_side(chain->extent.height, index);
    VkImageCreateInfo image = {
        .sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, .imageType = VK_IMAGE_TYPE_2D,
        .format = VK_FORMAT_B8G8R8A8_UNORM, .extent = {texture->width, texture->height, 1},
        .mipLevels = 1, .arrayLayers = 1, .samples = VK_SAMPLE_COUNT_1_BIT,
        .usage = VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT};
    VkMemoryRequirements needs;
    if (vk->CreateImage(vk->handle, &image, NULL, &texture->image))
        return false;
    vk->GetImageMemoryRequirements(vk->handle, texture->image, &needs);
    if (!allocate(vk, &needs, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT, &texture->memory) ||
        vk->BindImageMemory(vk->handle, texture->image, texture->memory, 0))
        return false;
    VkImageViewCreateInfo view = {
        .sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = texture->image,
        .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = image.format,
        .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    if (vk->CreateImageView(vk->handle, &view, NULL, &texture->view))
        return false;
    VkDescriptorSetAllocateInfo sets = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO, NULL,
                                        chain->sets, 1, &chain->set_layout};
    if (vk->AllocateDescriptorSets(vk->handle, &sets, &texture->set))
        return false;
    VkDescriptorImageInfo source = {VK_NULL_HANDLE, texture->view,
                                    VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL};
    VkWriteDescriptorSet write = {
        .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = texture->set,
        .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
        .pImageInfo = &source};
    vk->UpdateDescriptorSets(vk->handle, 1, &write, 0, NULL);
    return true;
}

static void drop_staging(struct device *vk, struct staging *staging) {
    vk->DestroyBuffer(vk->handle, staging->buffer, NULL);
    vk->FreeMemory(vk->handle, staging->memory, NULL);
    memset(staging, 0, sizeof(*staging));
}

static bool grow_staging(struct device *vk, struct staging *staging, VkDeviceSize size) {
    if (staging->size >= size)
        return true;
    drop_staging(vk, staging);
    VkBufferCreateInfo info = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = size,
                               .usage = VK_BUFFER_USAGE_TRANSFER_SRC_BIT};
    VkMemoryRequirements needs;
    if (vk->CreateBuffer(vk->handle, &info, NULL, &staging->buffer))
        return false;
    vk->GetBufferMemoryRequirements(vk->handle, staging->buffer, &needs);
    if (!allocate(vk, &needs, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                  VK_MEMORY_PROPERTY_HOST_COHERENT_BIT, &staging->memory) ||
        vk->BindBufferMemory(vk->handle, staging->buffer, staging->memory, 0) ||
        vk->MapMemory(vk->handle, staging->memory, 0, VK_WHOLE_SIZE, 0, &staging->data)) {
        drop_staging(vk, staging);
        return false;
    }
    staging->size = size;
    return true;
}

static bool make_pass(struct swapchain *chain) {
    VkAttachmentDescription screen = {
        .format = chain->format, .samples = VK_SAMPLE_COUNT_1_BIT,
        .loadOp = VK_ATTACHMENT_LOAD_OP_LOAD, .storeOp = VK_ATTACHMENT_STORE_OP_STORE,
        .stencilLoadOp = VK_ATTACHMENT_LOAD_OP_DONT_CARE,
        .stencilStoreOp = VK_ATTACHMENT_STORE_OP_DONT_CARE,
        .initialLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR,
        .finalLayout = VK_IMAGE_LAYOUT_PRESENT_SRC_KHR};
    VkAttachmentReference target = {0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
    VkSubpassDescription subpass = {.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS,
                                    .colorAttachmentCount = 1, .pColorAttachments = &target};
    /* Dopo tutto cio' che ha fatto il gioco, che puo' aver scritto l'immagine in ogni modo. */
    VkSubpassDependency after = {
        .srcSubpass = VK_SUBPASS_EXTERNAL, .srcStageMask = VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
        .dstStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,
        .srcAccessMask = VK_ACCESS_MEMORY_WRITE_BIT,
        .dstAccessMask = VK_ACCESS_COLOR_ATTACHMENT_READ_BIT |
                         VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT};
    VkRenderPassCreateInfo info = {
        .sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO, .attachmentCount = 1,
        .pAttachments = &screen, .subpassCount = 1, .pSubpasses = &subpass,
        .dependencyCount = 1, .pDependencies = &after};
    return !chain->device->CreateRenderPass(chain->device->handle, &info, NULL, &chain->pass);
}

static bool make_pipeline(struct swapchain *chain) {
    struct device *vk = chain->device;
    VkSamplerCreateInfo sampler = {
        .sType = VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO,
        .addressModeU = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .addressModeV = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE,
        .addressModeW = VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE};
    if (vk->CreateSampler(vk->handle, &sampler, NULL, &chain->sampler))
        return false;
    VkDescriptorSetLayoutBinding binding = {0, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1,
                                            VK_SHADER_STAGE_FRAGMENT_BIT, &chain->sampler};
    VkDescriptorSetLayoutCreateInfo set = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 1,
        .pBindings = &binding};
    VkDescriptorPoolSize size = {VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, FEYORA_PLANES};
    VkDescriptorPoolCreateInfo pool = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO, .maxSets = FEYORA_PLANES,
        .poolSizeCount = 1, .pPoolSizes = &size};
    VkPushConstantRange range = {VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0,
                                 sizeof(struct push)};
    VkPipelineLayoutCreateInfo layout = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1,
        .pSetLayouts = &chain->set_layout, .pushConstantRangeCount = 1,
        .pPushConstantRanges = &range};
    if (vk->CreateDescriptorSetLayout(vk->handle, &set, NULL, &chain->set_layout) ||
        vk->CreateDescriptorPool(vk->handle, &pool, NULL, &chain->sets) ||
        vk->CreatePipelineLayout(vk->handle, &layout, NULL, &chain->layout))
        return false;

    VkShaderModuleCreateInfo codes[2] = {
        {.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = sizeof(hud_vert),
         .pCode = hud_vert},
        {.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = sizeof(hud_frag),
         .pCode = hud_frag}};
    VkShaderModule modules[2] = {VK_NULL_HANDLE, VK_NULL_HANDLE};
    VkPipelineShaderStageCreateInfo stages[2] = {
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
         .stage = VK_SHADER_STAGE_VERTEX_BIT, .pName = "main"},
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
         .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .pName = "main"}};
    VkPipelineVertexInputStateCreateInfo input = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo assembly = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_STRIP};
    VkPipelineViewportStateCreateInfo viewport = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO, .viewportCount = 1,
        .scissorCount = 1};
    VkPipelineRasterizationStateCreateInfo raster = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO, .lineWidth = 1};
    VkPipelineMultisampleStateCreateInfo samples = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
        .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT};
    /* L'alfa del gioco non si tocca: il desktop potrebbe usarlo come trasparenza. */
    VkPipelineColorBlendAttachmentState mix = {
        VK_TRUE, VK_BLEND_FACTOR_ONE, VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA, VK_BLEND_OP_ADD,
        VK_BLEND_FACTOR_ZERO, VK_BLEND_FACTOR_ONE, VK_BLEND_OP_ADD,
        VK_COLOR_COMPONENT_R_BIT | VK_COLOR_COMPONENT_G_BIT | VK_COLOR_COMPONENT_B_BIT |
        VK_COLOR_COMPONENT_A_BIT};
    VkPipelineColorBlendStateCreateInfo blend = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO, .attachmentCount = 1,
        .pAttachments = &mix};
    VkDynamicState changing[] = {VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR};
    VkPipelineDynamicStateCreateInfo dynamic = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO,
        .dynamicStateCount = COUNT(changing), .pDynamicStates = changing};
    VkGraphicsPipelineCreateInfo info = {
        .sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, .stageCount = 2,
        .pStages = stages, .pVertexInputState = &input, .pInputAssemblyState = &assembly,
        .pViewportState = &viewport, .pRasterizationState = &raster,
        .pMultisampleState = &samples, .pColorBlendState = &blend, .pDynamicState = &dynamic,
        .layout = chain->layout, .renderPass = chain->pass, .basePipelineIndex = -1};
    bool made = true;
    for (int index = 0; index < 2; ++index) {
        made = made && !vk->CreateShaderModule(vk->handle, &codes[index], NULL, &modules[index]);
        stages[index].module = modules[index];
    }
    made = made && !vk->CreateGraphicsPipelines(vk->handle, VK_NULL_HANDLE, 1, &info, NULL,
                                                &chain->pipeline);
    for (int index = 0; index < 2; ++index)
        vk->DestroyShaderModule(vk->handle, modules[index], NULL);
    return made;
}

static bool make_slots(struct swapchain *chain) {
    struct device *vk = chain->device;
    VkImage *images = NULL;
    VkCommandPoolCreateInfo pool = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, NULL,
                                    VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT,
                                    chain->family};
    if (vk->GetSwapchainImagesKHR(vk->handle, chain->handle, &chain->count, NULL) ||
        !(images = calloc(chain->count, sizeof(*images))) ||
        !(chain->slots = calloc(chain->count, sizeof(*chain->slots))) ||
        vk->GetSwapchainImagesKHR(vk->handle, chain->handle, &chain->count, images) ||
        vk->CreateCommandPool(vk->handle, &pool, NULL, &chain->pool)) {
        free(images);
        return false;
    }
    bool made = true;
    for (uint32_t index = 0; made && index < chain->count; ++index) {
        struct slot *slot = &chain->slots[index];
        VkImageViewCreateInfo view = {
            .sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, .image = images[index],
            .viewType = VK_IMAGE_VIEW_TYPE_2D, .format = chain->format,
            .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
        VkFramebufferCreateInfo frame = {
            .sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, .renderPass = chain->pass,
            .attachmentCount = 1, .pAttachments = &slot->view, .width = chain->extent.width,
            .height = chain->extent.height, .layers = 1};
        VkCommandBufferAllocateInfo commands = {
            VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, chain->pool,
            VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
        VkFenceCreateInfo fence = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO, NULL,
                                   VK_FENCE_CREATE_SIGNALED_BIT};
        VkSemaphoreCreateInfo semaphore = {.sType = VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO};
        made = !vk->CreateImageView(vk->handle, &view, NULL, &slot->view) &&
               !vk->CreateFramebuffer(vk->handle, &frame, NULL, &slot->framebuffer) &&
               !vk->AllocateCommandBuffers(vk->handle, &commands, &slot->commands) &&
               !vk->CreateFence(vk->handle, &fence, NULL, &slot->fence) &&
               !vk->CreateSemaphore(vk->handle, &semaphore, NULL, &slot->done);
        /* Un oggetto creato da un layer va registrato, o i layer successivi non lo conoscono. */
        if (made && vk->set_loader_data)
            made = !vk->set_loader_data(vk->handle, slot->commands);
        else if (made)
            *(void **)slot->commands = vk->key;
    }
    free(images);
    return made;
}

/* Con `destroy` chiude anche la swapchain: i semafori le servono fino all'ultimo. */
static void drop_resources(struct swapchain *chain, const VkAllocationCallbacks *allocator,
                           bool destroy) {
    struct device *vk = chain->device;
    for (uint32_t index = 0; chain->slots && index < chain->count; ++index) {
        struct slot *slot = &chain->slots[index];
        if (slot->fence)
            vk->WaitForFences(vk->handle, 1, &slot->fence, VK_TRUE, 1000000000);
        vk->DestroyFence(vk->handle, slot->fence, NULL);
        vk->DestroyFramebuffer(vk->handle, slot->framebuffer, NULL);
        vk->DestroyImageView(vk->handle, slot->view, NULL);
        for (unsigned plane = 0; plane < FEYORA_PLANES; ++plane)
            drop_staging(vk, &slot->staging[plane]);
    }
    for (unsigned plane = 0; plane < FEYORA_PLANES; ++plane) {
        struct texture *texture = &chain->textures[plane];
        vk->DestroyImageView(vk->handle, texture->view, NULL);
        vk->DestroyImage(vk->handle, texture->image, NULL);
        vk->FreeMemory(vk->handle, texture->memory, NULL);
        memset(texture, 0, sizeof(*texture));
    }
    vk->DestroyPipeline(vk->handle, chain->pipeline, NULL);
    vk->DestroyPipelineLayout(vk->handle, chain->layout, NULL);
    vk->DestroyDescriptorPool(vk->handle, chain->sets, NULL);
    vk->DestroyDescriptorSetLayout(vk->handle, chain->set_layout, NULL);
    vk->DestroySampler(vk->handle, chain->sampler, NULL);
    vk->DestroyRenderPass(vk->handle, chain->pass, NULL);
    vk->DestroyCommandPool(vk->handle, chain->pool, NULL);
    if (destroy)
        vk->DestroySwapchainKHR(vk->handle, chain->handle, allocator);
    for (uint32_t index = 0; chain->slots && index < chain->count; ++index)
        vk->DestroySemaphore(vk->handle, chain->slots[index].done, NULL);
    free(chain->slots);
    chain->slots = NULL;
    chain->pipeline = VK_NULL_HANDLE, chain->layout = VK_NULL_HANDLE, chain->sets = VK_NULL_HANDLE;
    chain->set_layout = VK_NULL_HANDLE, chain->sampler = VK_NULL_HANDLE;
    chain->pass = VK_NULL_HANDLE, chain->pool = VK_NULL_HANDLE;
}

static bool can_draw(struct swapchain *chain, uint32_t family) {
    struct device *vk = chain->device;
    VkQueueFamilyProperties families[32];
    uint32_t count = COUNT(families);
    vk->instance->GetPhysicalDeviceQueueFamilyProperties(vk->physical, &count, families);
    if (family >= count || !(families[family].queueFlags & VK_QUEUE_GRAPHICS_BIT))
        return false;
    chain->family = family;
    return make_pass(chain) && make_pipeline(chain) && make_slots(chain);
}

/* ------------------------------------------------------------ un fotogramma */
static void change_layout(struct device *vk, VkCommandBuffer commands, VkImage image,
                          VkImageLayout from, VkImageLayout to) {
    bool before = to == VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
    VkImageMemoryBarrier barrier = {
        .sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER,
        .srcAccessMask = before ? 0 : VK_ACCESS_TRANSFER_WRITE_BIT,
        .dstAccessMask = before ? VK_ACCESS_TRANSFER_WRITE_BIT : VK_ACCESS_SHADER_READ_BIT,
        .oldLayout = from, .newLayout = to, .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
        .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED, .image = image,
        .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    /* Prima di riscriverla si aspetta che i fotogrammi precedenti l'abbiano letta. */
    vk->CmdPipelineBarrier(
        commands, before ? VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT : VK_PIPELINE_STAGE_TRANSFER_BIT,
        before ? VK_PIPELINE_STAGE_TRANSFER_BIT : VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, 0, 0,
        NULL, 0, NULL, 1, &barrier);
}

/* Porta sulla scheda l'ultima immagine di FEYORA, se e' cambiata. Falso se non ce n'e'. */
static bool refresh(struct swapchain *chain, struct slot *slot, unsigned plane) {
    struct device *vk = chain->device;
    struct texture *texture = &chain->textures[plane];
    struct staging *staging = &slot->staging[plane];
    struct feyora_image image;
    uint32_t sequence;
    bool whole = false;
    for (int attempt = 0; attempt < 3 && !whole; ++attempt) {
        const void *pixels = feyora_picture(&chain->link, plane, &sequence, &image);
        if (sequence == texture->sequence)
            return true;
        VkDeviceSize size = (VkDeviceSize)image.width * image.height * 4;
        if (!pixels || !grow_staging(vk, staging, size))
            break;
        memcpy(staging->data, pixels, (size_t)size);
        whole = feyora_whole(chain->link.header, plane, sequence);
    }
    if (!whole)                 /* resta quella di prima, se c'era */
        return texture->sequence != 0;
    if (!texture->view && !make_texture(chain, plane)) {
        chain->state = FAILED;
        return false;
    }
    change_layout(vk, slot->commands, texture->image,
                  texture->sequence ? VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL
                                    : VK_IMAGE_LAYOUT_UNDEFINED,
                  VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
    VkBufferImageCopy copy = {.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1},
                              .imageExtent = {image.width, image.height, 1}};
    vk->CmdCopyBufferToImage(slot->commands, staging->buffer, texture->image,
                             VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &copy);
    change_layout(vk, slot->commands, texture->image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                  VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL);
    texture->sequence = sequence;
    texture->shown = image;
    return true;
}

static bool is_srgb(VkFormat format) {
    return format == VK_FORMAT_B8G8R8A8_SRGB || format == VK_FORMAT_R8G8B8A8_SRGB ||
           format == VK_FORMAT_A8B8G8R8_SRGB_PACK32;
}

static void draw(struct swapchain *chain, struct slot *slot, unsigned plane, float opacity) {
    struct device *vk = chain->device;
    struct texture *texture = &chain->textures[plane];
    struct feyora_image *image = &texture->shown;
    float wide = (float)chain->extent.width, tall = (float)chain->extent.height;
    struct push push = {
        {(float)image->x / wide * 2 - 1, (float)image->y / tall * 2 - 1,
         ((float)image->x + (float)image->width) / wide * 2 - 1,
         ((float)image->y + (float)image->height) / tall * 2 - 1},
        {(float)image->width / (float)texture->width,
         (float)image->height / (float)texture->height}, opacity, is_srgb(chain->format)};
    vk->CmdBindDescriptorSets(slot->commands, VK_PIPELINE_BIND_POINT_GRAPHICS, chain->layout, 0, 1,
                              &texture->set, 0, NULL);
    vk->CmdPushConstants(slot->commands, chain->layout,
                         VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0,
                         sizeof(push), &push);
    vk->CmdDraw(slot->commands, 4, 1, 0, 0);
}

static VkResult present(VkQueue queue, uint32_t family, struct swapchain *chain,
                        const VkPresentInfoKHR *info) {
    struct device *vk = chain->device;
    struct feyora_header *header = feyora_poll(&chain->link);
    if (!header)
        return vk->QueuePresentKHR(queue, info);
    feyora_frame(&chain->link, header);
    float opacity[FEYORA_PLANES];
    bool visible = false;
    for (unsigned plane = 0; plane < FEYORA_PLANES; ++plane)
        visible |= (opacity[plane] = feyora_opacity(header, plane)) > 0;
    if (!visible || chain->state == FAILED)
        return vk->QueuePresentKHR(queue, info);
    if (chain->state == UNTRIED) {
        chain->state = can_draw(chain, family) ? READY : FAILED;
        if (chain->state == FAILED) {
            fprintf(stderr, "[FEYORA] HUD non disegnabile in questo gioco: si usa la finestra\n");
            drop_resources(chain, NULL, false);
        }
    }
    uint32_t number = info->pImageIndices[0];
    if (chain->state != READY || family != chain->family || number >= chain->count)
        return vk->QueuePresentKHR(queue, info);

    struct slot *slot = &chain->slots[number];
    VkCommandBufferBeginInfo begin = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
                                      .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    if (vk->WaitForFences(vk->handle, 1, &slot->fence, VK_TRUE, 100000000) ||
        vk->ResetCommandBuffer(slot->commands, 0) ||
        vk->BeginCommandBuffer(slot->commands, &begin))
        return vk->QueuePresentKHR(queue, info);
    for (unsigned plane = 0; plane < FEYORA_PLANES; ++plane)
        if (opacity[plane] > 0 && !refresh(chain, slot, plane))
            opacity[plane] = 0;
    VkRenderPassBeginInfo pass = {
        .sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, .renderPass = chain->pass,
        .framebuffer = slot->framebuffer, .renderArea = {{0, 0}, chain->extent}};
    VkViewport viewport = {0, 0, (float)chain->extent.width, (float)chain->extent.height, 0, 1};
    vk->CmdBeginRenderPass(slot->commands, &pass, VK_SUBPASS_CONTENTS_INLINE);
    vk->CmdBindPipeline(slot->commands, VK_PIPELINE_BIND_POINT_GRAPHICS, chain->pipeline);
    vk->CmdSetViewport(slot->commands, 0, 1, &viewport);
    vk->CmdSetScissor(slot->commands, 0, 1, &pass.renderArea);
    for (unsigned plane = FEYORA_PLANES; plane-- > 0;)      /* il pannello sopra il contatore */
        if (opacity[plane] > 0)
            draw(chain, slot, plane, opacity[plane]);
    vk->CmdEndRenderPass(slot->commands);

    VkPipelineStageFlags few[8], *stages = few;
    if (vk->EndCommandBuffer(slot->commands) ||
        (info->waitSemaphoreCount > COUNT(few) &&
         !(stages = malloc(info->waitSemaphoreCount * sizeof(*stages))))) {
        chain->state = FAILED;      /* le immagini potrebbero essere rimaste a meta' */
        return vk->QueuePresentKHR(queue, info);
    }
    for (uint32_t index = 0; index < info->waitSemaphoreCount; ++index)
        stages[index] = VK_PIPELINE_STAGE_ALL_COMMANDS_BIT;
    VkSubmitInfo submit = {
        VK_STRUCTURE_TYPE_SUBMIT_INFO, NULL, info->waitSemaphoreCount, info->pWaitSemaphores,
        stages, 1, &slot->commands, 1, &slot->done};
    vk->ResetFences(vk->handle, 1, &slot->fence);
    VkResult sent = vk->QueueSubmit(queue, 1, &submit, slot->fence);
    if (stages != few)
        free(stages);
    if (sent) {
        chain->state = FAILED;
        return vk->QueuePresentKHR(queue, info);
    }
    for (unsigned plane = 0; plane < FEYORA_PLANES; ++plane)
        if (opacity[plane] > 0)
            __atomic_store_n(&header->planes[plane].drawn, chain->textures[plane].sequence,
                             __ATOMIC_RELEASE);
    VkPresentInfoKHR mine = *info;
    mine.waitSemaphoreCount = 1;
    mine.pWaitSemaphores = &slot->done;
    return vk->QueuePresentKHR(queue, &mine);
}

/* ------------------------------------------------------------ funzioni Vulkan sostituite */
static VKAPI_ATTR VkResult VKAPI_CALL layer_CreateInstance(
    const VkInstanceCreateInfo *info, const VkAllocationCallbacks *allocator, VkInstance *made) {
    VkLayerInstanceCreateInfo *chain = (VkLayerInstanceCreateInfo *)info->pNext;
    while (chain && !(chain->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO &&
                      chain->function == VK_LAYER_LINK_INFO))
        chain = (VkLayerInstanceCreateInfo *)chain->pNext;
    if (!chain)
        return VK_ERROR_INITIALIZATION_FAILED;
    PFN_vkGetInstanceProcAddr get = chain->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    chain->u.pLayerInfo = chain->u.pLayerInfo->pNext;
    PFN_vkCreateInstance create = (PFN_vkCreateInstance)get(VK_NULL_HANDLE, "vkCreateInstance");
    struct instance *vk = calloc(1, sizeof(*vk));
    if (!vk)
        return VK_ERROR_OUT_OF_HOST_MEMORY;
    VkResult result = create ? create(info, allocator, made) : VK_ERROR_INITIALIZATION_FAILED;
    if (result) {
        free(vk);
        return result;
    }
    vk->handle = *made;
    vk->key = key_of(*made);
    vk->get = get;
    vk->xlib = (create_surface)get(*made, "vkCreateXlibSurfaceKHR");
    vk->xcb = (create_surface)get(*made, "vkCreateXcbSurfaceKHR");
#define LOAD(name) vk->name = (PFN_vk##name)get(*made, "vk" #name);
    INSTANCE_FUNCTIONS(LOAD)
#undef LOAD
    ADD(instances, vk);
    return VK_SUCCESS;
}

static VKAPI_ATTR void VKAPI_CALL layer_DestroyInstance(VkInstance handle,
                                                        const VkAllocationCallbacks *allocator) {
    struct instance *vk;
    if (!handle)
        return;
    void *key = key_of(handle);
    TAKE(instances, vk, vk->key == key);
    if (vk) {
        vk->DestroyInstance(handle, allocator);
        free(vk);
    }
}

static VkResult remember_surface(VkResult result, uint64_t window, const VkSurfaceKHR *made) {
    struct surface *surface = result ? NULL : calloc(1, sizeof(*surface));
    if (surface) {
        surface->handle = *made;
        surface->window = window;
        ADD(surfaces, surface);
    }
    return result;
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_CreateXlibSurfaceKHR(
    VkInstance instance, const struct xlib_surface *info, const VkAllocationCallbacks *allocator,
    VkSurfaceKHR *made) {
    return remember_surface(instance_of(instance)->xlib(instance, info, allocator, made),
                            info->window, made);
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_CreateXcbSurfaceKHR(
    VkInstance instance, const struct xcb_surface *info, const VkAllocationCallbacks *allocator,
    VkSurfaceKHR *made) {
    return remember_surface(instance_of(instance)->xcb(instance, info, allocator, made),
                            info->window, made);
}

static VKAPI_ATTR void VKAPI_CALL layer_DestroySurfaceKHR(
    VkInstance instance, VkSurfaceKHR handle, const VkAllocationCallbacks *allocator) {
    struct surface *surface;
    TAKE(surfaces, surface, surface->handle == handle);
    free(surface);
    instance_of(instance)->DestroySurfaceKHR(instance, handle, allocator);
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_CreateDevice(
    VkPhysicalDevice physical, const VkDeviceCreateInfo *info,
    const VkAllocationCallbacks *allocator, VkDevice *made) {
    struct instance *instance = instance_of(physical);
    VkLayerDeviceCreateInfo *link = NULL, *data = NULL;
    for (VkLayerDeviceCreateInfo *item = (VkLayerDeviceCreateInfo *)info->pNext; item;
         item = (VkLayerDeviceCreateInfo *)item->pNext)
        if (item->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO) {
            if (item->function == VK_LAYER_LINK_INFO)
                link = item;
            else if (item->function == VK_LOADER_DATA_CALLBACK)
                data = item;
        }
    if (!instance || !link)
        return VK_ERROR_INITIALIZATION_FAILED;
    PFN_vkGetInstanceProcAddr get_instance = link->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    PFN_vkGetDeviceProcAddr get = link->u.pLayerInfo->pfnNextGetDeviceProcAddr;
    link->u.pLayerInfo = link->u.pLayerInfo->pNext;
    PFN_vkCreateDevice create = (PFN_vkCreateDevice)get_instance(instance->handle,
                                                                 "vkCreateDevice");
    struct device *vk = calloc(1, sizeof(*vk));
    if (!vk)
        return VK_ERROR_OUT_OF_HOST_MEMORY;
    VkResult result = create ? create(physical, info, allocator, made)
                             : VK_ERROR_INITIALIZATION_FAILED;
    if (result) {
        free(vk);
        return result;
    }
    vk->handle = *made;
    vk->key = key_of(*made);
    vk->physical = physical;
    vk->instance = instance;
    vk->get = get;
    vk->set_loader_data = data ? data->u.pfnSetDeviceLoaderData : NULL;
    instance->GetPhysicalDeviceMemoryProperties(physical, &vk->memory);
#define LOAD(name) vk->name = (PFN_vk##name)get(*made, "vk" #name);
    DEVICE_FUNCTIONS(LOAD)
#undef LOAD
    ADD(devices, vk);
    return VK_SUCCESS;
}

static VKAPI_ATTR void VKAPI_CALL layer_DestroyDevice(VkDevice handle,
                                                      const VkAllocationCallbacks *allocator) {
    struct device *vk;
    if (!handle)
        return;
    void *key = key_of(handle);
    TAKE(devices, vk, vk->key == key);
    if (!vk)
        return;
    struct swapchain *chain;
    struct queue *queue;
    for (;;) {                  /* il gioco dovrebbe averle gia' chiuse */
        TAKE(swapchains, chain, chain->device == vk);
        if (!chain)
            break;
        drop_resources(chain, NULL, false);
        feyora_disconnect(&chain->link);
        free(chain);
    }
    for (;;) {
        TAKE(queues, queue, queue->device == vk);
        if (!queue)
            break;
        free(queue);
    }
    vk->DestroyDevice(handle, allocator);
    free(vk);
}

static void remember_queue(struct device *vk, VkQueue handle, uint32_t family) {
    struct queue *queue;
    if (!handle)
        return;
    FIND(queues, queue, queue->handle == handle);
    if (!queue && (queue = calloc(1, sizeof(*queue)))) {
        queue->handle = handle;
        queue->device = vk;
        queue->family = family;
        ADD(queues, queue);
    }
}

static VKAPI_ATTR void VKAPI_CALL layer_GetDeviceQueue(VkDevice device, uint32_t family,
                                                       uint32_t index, VkQueue *queue) {
    struct device *vk = device_of(device);
    vk->GetDeviceQueue(device, family, index, queue);
    remember_queue(vk, *queue, family);
}

static VKAPI_ATTR void VKAPI_CALL layer_GetDeviceQueue2(
    VkDevice device, const VkDeviceQueueInfo2 *info, VkQueue *queue) {
    struct device *vk = device_of(device);
    vk->GetDeviceQueue2(device, info, queue);
    remember_queue(vk, *queue, info->queueFamilyIndex);
}

/* Vero se sul fotogramma si puo' disegnare; `info` riceve il permesso, se mancava. */
static bool drawable(struct device *vk, VkSwapchainCreateInfoKHR *info) {
    VkFormatProperties format;
    VkSurfaceCapabilitiesKHR surface;
    vk->instance->GetPhysicalDeviceFormatProperties(vk->physical, info->imageFormat, &format);
    if (info->imageColorSpace != VK_COLOR_SPACE_SRGB_NONLINEAR_KHR ||       /* HDR */
        info->flags & VK_SWAPCHAIN_CREATE_PROTECTED_BIT_KHR || info->imageArrayLayers != 1 ||
        !(format.optimalTilingFeatures & VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BLEND_BIT))
        return false;
    if (info->imageUsage & VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)
        return true;
    if (vk->instance->GetPhysicalDeviceSurfaceCapabilitiesKHR(vk->physical, info->surface,
                                                              &surface) ||
        !(surface.supportedUsageFlags & VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT))
        return false;
    info->imageUsage |= VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;
    return true;
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_CreateSwapchainKHR(
    VkDevice device, const VkSwapchainCreateInfoKHR *info, const VkAllocationCallbacks *allocator,
    VkSwapchainKHR *made) {
    struct device *vk = device_of(device);
    VkSwapchainCreateInfoKHR mine = *info;
    bool usable = drawable(vk, &mine);
    VkResult result = vk->CreateSwapchainKHR(device, usable ? &mine : info, allocator, made);
    struct swapchain *chain = result || !usable ? NULL : calloc(1, sizeof(*chain));
    if (!chain)
        return result;
    struct surface *surface;
    FIND(surfaces, surface, surface->handle == info->surface);
    chain->handle = *made;
    chain->device = vk;
    chain->format = info->imageFormat;
    chain->extent = info->imageExtent;
    feyora_open(&chain->link, surface ? surface->window : 0, chain->extent.width,
                chain->extent.height, 0);
    ADD(swapchains, chain);
    return result;
}

static VKAPI_ATTR void VKAPI_CALL layer_DestroySwapchainKHR(
    VkDevice device, VkSwapchainKHR handle, const VkAllocationCallbacks *allocator) {
    struct swapchain *chain;
    TAKE(swapchains, chain, chain->handle == handle);
    if (!chain) {
        device_of(device)->DestroySwapchainKHR(device, handle, allocator);
        return;
    }
    drop_resources(chain, allocator, true);
    feyora_disconnect(&chain->link);
    free(chain);
}

static VKAPI_ATTR VkResult VKAPI_CALL layer_QueuePresentKHR(VkQueue handle,
                                                            const VkPresentInfoKHR *info) {
    struct queue *queue;
    struct swapchain *chain = NULL;
    FIND(queues, queue, queue->handle == handle);
    if (info->swapchainCount == 1)
        FIND(swapchains, chain, chain->handle == info->pSwapchains[0]);
    if (queue && chain)
        return present(handle, queue->family, chain, info);
    return device_of(handle)->QueuePresentKHR(handle, info);
}

/* ------------------------------------------------------------ collegamento al loader */
static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL layer_GetInstanceProcAddr(VkInstance, const char *);
static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL layer_GetDeviceProcAddr(VkDevice, const char *);

#define ENTRY(name) {"vk" #name, (PFN_vkVoidFunction)layer_##name}
struct entry { const char *name; PFN_vkVoidFunction function; };
static const struct entry instance_entries[] = {
    ENTRY(GetInstanceProcAddr), ENTRY(CreateInstance), ENTRY(DestroyInstance),
    ENTRY(CreateDevice), ENTRY(CreateXlibSurfaceKHR), ENTRY(CreateXcbSurfaceKHR),
    ENTRY(DestroySurfaceKHR)};
static const struct entry device_entries[] = {
    ENTRY(GetDeviceProcAddr), ENTRY(DestroyDevice), ENTRY(GetDeviceQueue), ENTRY(GetDeviceQueue2),
    ENTRY(CreateSwapchainKHR), ENTRY(DestroySwapchainKHR), ENTRY(QueuePresentKHR)};

static PFN_vkVoidFunction find(const struct entry *entries, size_t count, const char *name) {
    for (size_t index = 0; index < count; ++index)
        if (!strcmp(entries[index].name, name))
            return entries[index].function;
    return NULL;
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL layer_GetDeviceProcAddr(VkDevice device,
                                                                        const char *name) {
    struct device *vk = device_of(device);
    PFN_vkVoidFunction next = vk ? vk->get(device, name) : NULL;
    PFN_vkVoidFunction mine = find(device_entries, COUNT(device_entries), name);
    return next && mine ? mine : next;      /* un'estensione spenta resta spenta */
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL layer_GetInstanceProcAddr(VkInstance instance,
                                                                          const char *name) {
    PFN_vkVoidFunction mine = find(instance_entries, COUNT(instance_entries), name);
    struct instance *vk = instance ? instance_of(instance) : NULL;
    if (!vk)                    /* il loader chiede vkCreateInstance quando non c'e' ancora */
        return mine;
    PFN_vkVoidFunction next = vk->get(instance, name);
    if (!mine)
        mine = find(device_entries, COUNT(device_entries), name);
    return next && mine ? mine : next;
}

/* Un gioco: aperto da FEYORA, o da Steam anche se era gia' acceso. */
static bool wanted(void) {
    const char *legacy = getenv("FEYORA_LEGACY");
    if ((!(legacy && !strcmp(legacy, "1")) && !getenv("SteamAppId") && !getenv("SteamGameId")) ||
        feyora_restricted())
        return false;
    struct feyora_link link = {.fd = -1};
    bool open = feyora_connect(&link);
    feyora_disconnect(&link);
    return open;
}

EXPORT VKAPI_ATTR VkResult VKAPI_CALL vkNegotiateLoaderLayerInterfaceVersion(
    VkNegotiateLayerInterface *version) {
    if (version->sType != LAYER_NEGOTIATE_INTERFACE_STRUCT ||
        version->loaderLayerInterfaceVersion < 2 || !wanted())
        return VK_ERROR_INITIALIZATION_FAILED;
    version->loaderLayerInterfaceVersion = 2;
    version->pfnGetInstanceProcAddr = layer_GetInstanceProcAddr;
    version->pfnGetDeviceProcAddr = layer_GetDeviceProcAddr;
    version->pfnGetPhysicalDeviceProcAddr = NULL;
    return VK_SUCCESS;
}
