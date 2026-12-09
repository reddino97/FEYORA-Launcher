#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <GameInput.h>
#include <atomic>

using GuideNotify = void(__stdcall*)(BOOL pressed);

namespace {
IGameInput* g_gameInput = nullptr;
GameInputCallbackToken g_token = GAMEINPUT_INVALID_CALLBACK_TOKEN_VALUE;
std::atomic<GuideNotify> g_notify{ nullptr };

void CALLBACK onSystemButton(GameInputCallbackToken, void*, IGameInputDevice*, uint64_t,
                             GameInputSystemButtons current, GameInputSystemButtons previous) {
    const bool pressed = (current & GameInputSystemButtonGuide) != 0;
    const bool wasPressed = (previous & GameInputSystemButtonGuide) != 0;
    if (pressed != wasPressed) {
        if (const auto notify = g_notify.load()) notify(pressed ? TRUE : FALSE);
    }
}
}

extern "C" __declspec(dllexport) BOOL __cdecl feyora_guide_start(GuideNotify notify) {
    if (!notify) return FALSE;
    if (g_gameInput) return TRUE;

    if (FAILED(GameInputCreate(&g_gameInput))) {
        g_gameInput = nullptr;
        return FALSE;
    }

    // v2+ focus flags: allow background controller input and Guide notifications.
    // The bridge subscribes only to the system Guide button, never gamepad controls.
    g_gameInput->SetFocusPolicy(static_cast<GameInputFocusPolicy>(0x40 | 0x80));
    g_notify.store(notify);
    const HRESULT hr = g_gameInput->RegisterSystemButtonCallback(
        nullptr, GameInputSystemButtonGuide, nullptr, onSystemButton, &g_token);
    if (FAILED(hr)) {
        g_notify.store(nullptr);
        g_gameInput->Release();
        g_gameInput = nullptr;
        g_token = GAMEINPUT_INVALID_CALLBACK_TOKEN_VALUE;
        return FALSE;
    }
    return TRUE;
}

extern "C" __declspec(dllexport) void __cdecl feyora_guide_stop() {
    g_notify.store(nullptr);
    if (g_gameInput) {
        if (g_token != GAMEINPUT_INVALID_CALLBACK_TOKEN_VALUE)
            g_gameInput->UnregisterCallback(g_token, 5000000);
        g_gameInput->Release();
        g_gameInput = nullptr;
        g_token = GAMEINPUT_INVALID_CALLBACK_TOKEN_VALUE;
    }
}
