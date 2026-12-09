# FEYORA HUD — Architecture review

## Scope

This document records phase 1 of the HUD work: the existing application structure, reuse points, technical constraints, and the proposed boundary for the first implementation module. No overlay code or Windows settings have been changed in this phase.

## Existing application

- `main.py` starts one local FastAPI server and creates one `pywebview` window using the Edge Chromium runtime. It exposes a small native API to JavaScript.
- `server.py` owns the launcher API, game launch requests, settings persistence, system helpers, and cache/memory mode. User settings are stored in the existing launcher data file through `load_data` and `save_data`.
- `static/index.html`, `static/app.js`, and `static/style.css` form the current launcher UI. Modal focus and controller navigation are handled in JavaScript.
- `static/gamepad.js` polls the browser Gamepad API only while its page is visible and focused. It therefore cannot open a panel after the game takes foreground.
- Game launch currently starts the selected executable or URI and enables the existing cache manager's game mode. The launch route does not track the resulting game process or window.
- `feyora.spec` packages the Python application and static assets into the existing executable. There is no overlay executable or second WebView today.

## Reuse and boundaries

The HUD should reuse the current settings file, server process, game metadata, launch lifecycle, and cache manager. It should not create a second launcher instance or a second WebView2 runtime.

The overlay should run in a separate, lightweight FEYORA host process rather than depending on the launcher's WebView process lifetime. The launcher can start the host when the overlay setting is enabled and coordinate game/session metadata through authenticated local IPC. The host should exit when disabled or when no game/session requires it, avoiding an idle permanent process. It must not be a second full launcher or load WebView2. Whether it needs a Windows service is not established; prefer a normal user process unless a tested requirement proves otherwise.

A small native input layer is needed for a global keyboard shortcut and controller input while the game is foreground. Reading controller state must not install a global input hook; FEYORA should leave game input alone while the panel is closed.

The control center and the performance HUD should be separate visibility surfaces. The control center can be hidden with no render loop. The performance HUD, when enabled, is an independent lightweight window with an update interval chosen by its display level.

## First module boundary

The first implementation module is the Bottom Control Center shell only:

1. Start and stop on demand, independently of the launcher window, under a narrow lifecycle controlled by FEYORA.
2. Show and hide from a configurable keyboard shortcut and controller combination.
3. Animate from the bottom edge in the 180–250 ms target range, without pausing the game.
4. Support D-pad navigation, A selection, B close/back, and LB/RB category changes.
5. Remember the last category for the current session.
6. Restore focus to the previously active game window on close when Windows permits foreground activation.
7. Scale and position for the active monitor and DPI.
8. Avoid a continuous draw/update loop while hidden.

Only implemented functions will be shown as actionable controls. Later modules can register panels and capability metadata with the shell.

## Window and input constraints

Use a native layered top-level window for transparency and composition. Prefer a simple translucent surface and GPU-friendly transforms; avoid backdrop blur. Windows documents layered-window support through `WS_EX_LAYERED` and `SetLayeredWindowAttributes` ([Microsoft Learn](https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features)).

Register the keyboard shortcut with `RegisterHotKey`; do not poll keyboard state or install a keyboard hook while the overlay is hidden ([Microsoft Learn](https://learn.microsoft.com/en-us/windows/desktop/api/winuser/nf-winuser-registerhotkey)). Controller input should use a native state-query path with a modest polling interval and edge detection. It must not swallow or synthesize input for the game.

Per-monitor DPI must be handled by the overlay window. Windows recommends Per-Monitor V2 for applications that need to adapt to monitor DPI changes ([Microsoft Learn](https://learn.microsoft.com/en-us/windows/win32/hidpi/high-dpi-desktop-application-development-on-windows)). Because WebView2 already creates windows in this process, DPI awareness must be checked before changing process defaults; the overlay must not change FEYORA's process-wide DPI mode after startup.

The target compatibility is windowed and borderless fullscreen. Exclusive fullscreen may cover a normal desktop overlay and is outside the guaranteed first-module boundary. Foreground activation is subject to Windows focus rules, so focus restoration must be handled as a best-effort operation and verified on supported Windows versions.

## Game Bar setting

When the user enables FEYORA's overlay setting, FEYORA should disable Xbox Game Bar only for the current Windows user, retain the exact prior values, and restore them when the setting is turned off. It must not uninstall Game Bar, edit machine-wide policy, require administrator rights, or alter services/drivers.

The commonly cited values are `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\GameDVR\\AppCaptureEnabled` and `HKCU\\System\\GameConfigStore\\GameDVR_Enabled`. Microsoft-hosted Q&A guidance associates setting these to `0` with disabling Game Bar/captures and notes that sign-out or restart may be needed ([Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/5892017/need-to-prevent-gamebar-from-opening-ever-under-an)). This is not a documented public API contract, so implementation must be reversible, preserve missing-vs-existing values, detect policy conflicts, report when a restart is needed, and avoid claiming that the change took effect until verified.

## Scaling provider boundary

Magpie is the current optional scaling backend. FEYORA does not bundle it in its own build; when requested, it downloads the official stable portable x64 release into `%APPDATA%/FEYORA/components/Magpie`. The Scaling panel can install it, while Settings → System → Aggiorna componenti checks for and installs a newer stable release. The adapter detects or launches the managed installation and exposes scaling toggling and active-state reporting. Magpie focuses on image scaling and does not provide Frame Generation ([Magpie FAQ](https://github.com/Blinue/Magpie/wiki/FAQ-%28EN%29)).

The Magpie 0.13.0 source archive supplied for this work reveals an internal message window (`Magpie_Hotkey`) that routes `WM_HOTKEY` action zero to Magpie's scale toggle. FEYORA targets that implementation detail to switch scaling on/off from the HUD, after returning foreground focus to the game. This is version-specific and must be checked again when Magpie changes its hotkey service. The official integration notes document state notifications (`MagpieScalingChanged`) and the scaled-window class, but not a stable public start/stop API ([programmatic integration notes](https://github.com/Blinue/Magpie/wiki/Interact-with-Magpie-programally)).

## Reference implementation comparison

Winhanced's public FAQ says its background service continues game tracking, overlay, and HUD operation when the main app is closed. It also distinguishes its own in-game overlay from a separate Xbox Game Bar HUD widget. This supports separating the always-available gaming surface from the launcher UI, but the public material does not establish that Winhanced uses two full applications or disclose its IPC design ([Winhanced FAQ](https://winhanced.com/faq), [overlay patch notes](https://www.winhanced.com/support/patch-notes/1-0-beta/)). FEYORA should borrow the lifecycle idea, not assume Winhanced's internal implementation.

## Later modules and prerequisites

- Magpie provider: keep the external application optional and revalidate the 0.13.0 internal hotkey-window bridge against each supported release.
- Lossless Scaling: not enabled in the current HUD plan; reconsider only if the user requests it and a supported external control path is verified.
- Performance HUD: select a documented Windows metrics source, centralize sampling, and distinguish real from generated frames only where the provider reports that data.
- Audio/system controls: use Windows APIs and expose only capabilities supported on the current device.
- Session management: add game process/window tracking to the launch path before showing game-specific controls.
- Capture and widgets: load services on demand and stop them when hidden or unused.

## Phase 1 result

The existing server, settings store, launch path, and UI input system are reusable. The primary missing capability is a lightweight native overlay host that remains available when the launcher window is closed and the game owns foreground. The first module can be added without another WebView; the host should be demand-started and coordinate with the launcher over local IPC. Its startup, shutdown, input, and focus behavior must be validated on Windows before adding feature panels.

## Phase 2 result: initial native shell

The first shell is implemented in `hud_host.py` and is launched by `hud_manager.py` as a separate invocation of the FEYORA executable (or Python entry point). The helper handles its host flag before normal single-instance/server/WebView startup, so it does not create another launcher window or server. It creates a click-through translucent dim layer and a bottom panel, registers the selected Ctrl+Alt+F8/F9/F10 shortcut, and polls XInput with edge detection for the controller shortcut. The default shortcut is `Start + Select` (`XINPUT_GAMEPAD_START | XINPUT_GAMEPAD_BACK`), avoiding the Guide system button reserved by Xbox/Game Bar. Older saved Guide bindings are migrated to this chord. If unavailable, the host retains the existing `LB + RB + View + Menu` fallback; `LB + RB + L3 + R3` is also supported. The panel accepts A/Enter to resume and B/Escape to close; focus return to the previously active window is best-effort. The helper is stopped by turning the FEYORA HUD setting off and remains available while the main launcher window is closed.

The settings toggle is in General. In Native mode, enabling it snapshots the current per-user Game Bar values, writes the disabled values, then starts the helper; if startup fails, it restores the prior registry state. Disabling restores the exact prior values/types and removes values that were originally absent. Policy-managed Game Bar settings are left untouched. Windows reports that these changes may need a sign-out or restart. If a launcher shutdown is interrupted, the next startup reconciles the registry with the saved toggle. In Xbox Game Bar mode, FEYORA restores/retains Game Bar settings and keeps the helper resident; Start+Select invokes the native HUD and Guide remains assigned to Game Bar. The independent vertical Game Bar widget remains available separately.

## Phase 3 result: interactive Control Center

The host now shows six keyboard/controller navigable categories: Home, Scaling, Performance, Audio, Captures, and System. D-pad or arrow keys move through actions, left/right or LB/RB change categories, A/Enter selects, and B/Escape returns to the game. Home can resume the game or reopen the launcher. Audio sends the standard Windows volume-up/down/mute media keys and can open the Windows volume mixer and sound settings. Captures opens Windows screen clipping or the screenshots folder; System opens Game Bar settings. Scaling uses the Magpie 0.13.0 hotkey window to toggle its fullscreen scaling for the foreground game, and can open Magpie's main app. The panel hides and restores game focus before sending the scaling command.

This remains a first HUD milestone. Magpie integration is limited to scaling start/stop and active-state detection; it does not expose Frame Generation or other settings in FEYORA. The adapter is pinned to Magpie 0.13.0's internal hotkey window, so future Magpie versions need compatibility verification. The Performance page still offers Task Manager rather than live FPS/frametime metrics. Audio controls hand off to Windows; video recording and game/session tracking are not implemented. Mouse input is not part of this controller-first panel. The fallback 50 Hz XInput query and physical Start+Select behavior still need device-level validation.

## Phase 4: Xbox Game Bar widget

The separate UWP widget project under `gamebar_widget` uses Microsoft's Game Bar SDK and is built by `scripts/build_hud_widget.ps1`. The first widget exposes working Windows volume commands and Spotify transport commands through FEYORA's registered `feyora-hud:` URI and the existing HUD host. Its AppX package is generated under `dist/FEYORA/components/GameBarWidget`; a local per-build code-signing certificate is used and the generated `Install.ps1` asks before trusting that development certificate. The private key is temporary and is not placed in the repository.

Settings now offer Native and Xbox Game Bar modes. Native mode disables Game Bar while FEYORA HUD is enabled. Xbox mode leaves Game Bar enabled; Start+Select continues to open the native HUD, and the separate vertical widget remains available in Game Bar. The Game Bar widget must be installed and added from Game Bar's widget menu. The separate FEYORA Home app for Xbox Full Screen Experience is no longer built or installed; the widget remains the supported extension. Magpie is intentionally absent from the widget until foreground-window handoff can be guaranteed there.

## Independent vertical Game Bar extension (December 2026)

The widget is a separate native UWP XAML interface, designed at 420 ? 700 with a minimum width of 320. Its seven sections have their own focus, scrolling, buttons, model selection, live metric cards, Spotify controls and Discord friend list. No image of the native HUD, transparent hit-target overlay, or native HUD navigation is used. On upgrade, the previously wide widget is resized once to the vertical layout; subsequent user resizing is preserved.

`gamebar_service.py` starts with the desktop launcher independently of `hud_enabled`. It reuses the Magpie and performance providers plus the launcher's authenticated Spotify/Discord APIs. `gamebar_bridge.py` exchanges only data and allowlisted actions through the widget's `LocalState/FeyoraWidget` directory. The native HUD process has no bridge integration. `gamebar_osd.py` owns a separate click-through performance surface for the extension.

Commands are session-scoped, ordered, consumed once and expire. Actions requiring focus wait for the widget's dismissal acknowledgement; timeouts cancel the action. The service remembers the previous game target. Hidden widgets stop refresh work and sampling unless their own performance OSD is enabled. No loopback exemption or new listener is required.

The launcher must be running, but the native HUD can remain off. If native HUD is also enabled, select the Game Bar-compatible mode to avoid the existing native-mode Game Bar suppression. Install launcher and widget together. The setup installs missing frameworks separately to avoid unused `DependencyPath` entries (`0x80073CF3`) and removes old versioned widget packages during upgrades.

Automated checks cover data-only IPC, independent service startup, action routing, sampler lifecycle and dismissal-before-focus behavior. Compilation validates the XAML/C# app. Physical-controller navigation, visual sizing inside Game Bar and real-game foreground handoff require interactive device verification.
