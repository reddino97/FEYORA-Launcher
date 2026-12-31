# FEYORA HUD — Architecture review

## Scope

This document records phase 1 of the HUD work: the existing application structure, reuse points, technical constraints, and the proposed boundary for the first implementation module. No overlay code or Windows settings have been changed in this phase.

## Existing application

- `main.py` starts one local FastAPI server and creates one `pywebview` window using the Edge Chromium runtime. It exposes a small native API to JavaScript.
- `server.py` owns the launcher API, game launch requests, settings persistence, system helpers, and cache/memory mode. User settings are stored in the existing launcher data file through `load_data` and `save_data`.
- `static/index.html`, `static/app.js`, and the style sheets listed in `index.html` form the current launcher UI. Colors live only in `static/themes.css`; `static/app.css` is compiled Tailwind, loaded in a cascade layer so the other sheets override it without `!important`. Modal focus and controller navigation are handled in JavaScript.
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

## Linux Gamescope overlay window

When FEYORA runs inside Gamescope (`run-gamescope.sh`), `gamescope_overlay.py` shows the panel as a transparent X11 window tagged `STEAM_OVERLAY`. Gamescope composites it above the focused game, scales it to the output and leaves focus on the game. Nothing is injected into the game, so 32-bit and EGL titles are not excluded by design. The HUD host process owns the window, grabs every known gamepad while the panel is visible, and ignores the duplicate Guide press produced by Steam Input's virtual pad. The game must run in the same Gamescope instance.

The panel has eight sections. `gamescope_overlay.py` splits the work across three threads: controller input selects, a worker runs commands and reads metrics (only while the panel is open), GTK draws an immutable `View`. `gamescope_view.py` builds that view (sections, pop-up lists, labels), `gamescope_panel.py` draws and animates it, and `gamescope_canvas.py` provides the shared drawing primitives with the launcher's theme colours; its fonts and icons are generated from the launcher's by `build-hud-assets.py`. `gamescope_system.py` holds the system functions and uses Gamescope's root-window atoms, `gamescopectl`, `wpctl`, `pw-dump`, `powerprofilesctl` and sysfs; `gamescope_media.py` handles MPRIS players and artwork, and opens players on the desktop through `systemd-run --user`, outside Gamescope. The FPS counter (`gamescope_osd.py`) is a second window tagged `GAMESCOPE_EXTERNAL_OVERLAY`, updated twice per second from the per-frame messages Gamescope sends on its `mangoapp` System V queue. That queue has a single consumer, so running `mangoapp` at the same time would split the frames between the two. Window switching lives in `gamescope_windows.py`. Outside Steam mode Gamescope always focuses the window mapped last and offers no way to pick another, but it skips fully transparent ones: to raise a window, FEYORA sets `_NET_WM_WINDOW_OPACITY` to 0 on those above it, then rewrites `GAMESCOPECTRL_BASELAYER_WINDOW` (as 0, which forces nothing) so that focus is evaluated again. Nothing is unmapped or minimised, so games are not disturbed. Each hidden window carries its previous opacity in `_FEYORA_HIDDEN`, which lets a restarted overlay restore it after a crash; a once-per-second check returns to the previously used window when the front one closes. The gamepad mouse (`PadMouse` in `gamescope_discord.py`) grabs the controllers and drives the pointer through XTEST for the processes the user chose. Gamescope only draws the pointer of a real mouse, so `OverlayWindow` draws its own, converting the position inside the front window to screen coordinates. Discord follows the same rules and the same keys; the only difference is that the mouse is switched on for it the first time it comes to the front, or whenever it is opened from the launcher. The launcher's Discord button sends `SIGUSR2` to the overlay, which moves Discord from the desktop, asking for a second press if that would end a call; `SIGUSR1` only raises it. Force-closing a window ends its process tree, or the whole Steam client without its games. Closing a game targets the children of Steam's `SteamLaunch` reaper, or the window's own process tree outside Steam. Discord Social and the Game Bar settings remain Windows only.

The panel is black glass and Gamescope blurs the game behind it in real time (`GAMESCOPE_BLUR_MODE` 1, only where overlay windows are translucent). The mode is set only while the panel is open, and suspended for three seconds after a scaling choice, because Gamescope skips its filters while blurring. `gamescope_keyboard.py` holds the state of the on-screen keyboard, used for Wi-Fi passwords and, in gamepad mouse mode, for typing into other programs: it opens after a click when the X cursor is a text one, and characters go through XTEST with unshifted or spare keycodes, because Gamescope decides the modifiers. `gamescope_network.py` reads and changes connections through `nmcli`; Wi-Fi passwords travel on standard input, never as arguments. `gamescope_bluetooth.py` talks to BlueZ through `busctl`; discovery runs in a `bluetoothctl` process, because BlueZ stops it when the client that asked for it exits, and only while the device list is open. Gamescope blends overlays in linear light, so `GLASS` in `gamescope_panel.py` uses alpha 0.95 to look like 75% black. `game_mods.py` manages OptiScaler (a per-game local protonfix that sets `PROTON_USE_OPTISCALER`) and NoExcuse-FG (downloaded from its author, checked by hash, installed next to the game's own library). Both fail closed: they need Steam to list the game as single-player only and no anti-cheat file in its folder.

VRR and HDR are requested through Gamescope's root-window atoms (`SCREEN` in `gamescope_system.py`); the tiles are disabled unless Gamescope reports that the output supports them, which in a nested session depends on the desktop's own display settings. The choice is saved with the overlay preferences and applied again at start. Controller charge is read from sysfs once a minute while the panel is closed.

Panel motion runs in GTK's frame clock with interruptible springs. The tick callback removes itself once everything has settled, so an idle or closed panel draws nothing; text layouts are cached because composing them dominated the frame cost. The launcher's **Reduce motion** setting is re-read whenever the panel opens.

### Fullscreen windows

Gamescope upscales a window smaller than the output, which blurs text. `gamescope_fullscreen.py`, a thread in the launcher process so that it works with the overlay off, listens for `MapNotify` and asks Gamescope to add `_NET_WM_STATE_FULLSCREEN`. Do not replace it with `--force-windows-fullscreen`: that also resizes games running below the output resolution, which breaks FSR. Fixed-size windows are resized only when they set `WM_CLIENT_LEADER`, as GTK and Qt do and SDL, GLFW and Wine do not. The original size is kept in the `_FEYORA_SIZE` property, because `LaunchWatch` tells launchers from games by size.

### Desktop services

`session_services.py` runs in the overlay process and stands in for the desktop only where needed:

| Where | Notifications | Media keys, passwords |
| --- | --- | --- |
| Gamescope on the desktop | heard with `busctl monitor` | GNOME |
| Game mode | heard with `busctl monitor` | FEYORA |
| FEYORA session (Legacy) | FEYORA owns the bus name | FEYORA |

GNOME keeps the notification name in game mode, because it is still running on another virtual terminal. polkit picks its agent by session, and everything the Flatpak starts belongs to the desktop's one, so there FEYORA cannot register for the session. `PolkitAgent.run` registers for a single process instead, the parent of `pkexec`, which covers FEYORA's own commands but not those of other programs.

## FEYORA Legacy: the overlay without Gamescope

`FEYORA_LEGACY=1`, set by the Legacy Flatpak and by `run-legacy.sh`, selects the desktop hooks; `session.py` is the only place that reads it for the rest of the code (`host.py` reads the variable itself, since it is imported by everything). The overlay host, worker, view and drawing code are shared. `GameSystem._connect`, `_open_windows`, `_open_frames` and `_candidates`, and `OverlayWindow._open_window` and `_show_window`, are the seams that `legacy_overlay.py` overrides.

- **The HUD is drawn in the game's frame** when a hook is connected, and in a window otherwise. `HudSurface` (`legacy_overlay.py`) makes that choice and re-checks it every 250 ms: a game counts as connected while it has presented within the last second, and as broken if ten frames pass without the HUD being drawn.
- **Hooks** live in `frame_layer/`: `frame_vulkan.c` is an implicit Vulkan layer, `frame_gl.c` an `LD_PRELOAD` library for GLX and EGL. FEYORA draws with Cairo into a sealed memfd; the hook only uploads and blends it before the present. `frame_shared.h` is the protocol, and its header layout must match `legacy_frame.py` byte for byte. The abstract `SEQPACKET` socket `feyora-frame-<uid>` passes the descriptor, which works across Flatpak and Steam's container.
- **Scope of the layer.** `legacy_frame.install()` registers it for the user at start and `uninstall()` removes it on exit. Every Vulkan program would load it, so it declines during loader negotiation unless the process belongs to a game launch and FEYORA is listening. The OpenGL hook reaches only games FEYORA starts itself.
- **Fallback cases**: HDR, protected swapchains, formats without blending, and surfaces under 320x200. `FEYORA_FRAME=0` disables the hooks; `DISABLE_FEYORA_FRAME=1` disables the layer for one game.
- **Building**: `frame_layer/build.sh DIR [64] [32]`; run `frame_layer/build.sh --shaders` after editing `hud.vert` or `hud.frag` to regenerate `hud_spirv.h`. `run-legacy.sh` and `build-flatpak.sh --legacy` call it.
- **Windows** are override-redirect, click-through X11 windows, which Mutter keeps above fullscreen games without focusing them. They are unmapped whenever nothing is shown, so the compositor can scan the game out directly; the FPS counter is only as large as its card.
- **Window list and focus** come from `_NET_CLIENT_LIST_STACKING` and `_NET_ACTIVE_WINDOW`; switching sends a pager activation request. `DesktopWindows.follow` never moves focus, because a Wayland window in front is invisible to X11. Process ids come from the X-Resource extension, since `_NET_WM_PID` is namespaced inside a Flatpak.
- **The game** is a window whose process inherited `FEYORA_LEGACY=1`, runs under Steam's reaper, or appeared during a launch. Other desktop programs must never qualify: "Close game" terminates processes.
- **Frame times** come from the hook, or from XDamage notifications on the game's window without one. The FPS limit also lives in the hook, so it needs one. **Captures** are `XGetImage` on the game's window; an HUD drawn in the frame is hidden while the capture is taken.
- **Pointer and keyboard** go through a `uinput` device. XTEST is only the fallback: under GNOME Wayland, Xwayland routes it through the remote-desktop portal, which asks for permission. The desktop draws the pointer. Never emit `uinput` events in tests: they reach the real session.

### The FEYORA session

`linux_session/legacy-setup.sh` adds a login session that runs Mutter with FEYORA as its only client. `game_mode.py` installs it and writes `session/command`, which says what to open. The root-owned copy of `legacy-session.sh` supervises it, so it keeps working when the Flatpak is broken.

- **Failure count.** It is written to disk before each start and cleared 20 seconds after FEYORA sends `ready`, so a hard lock-up followed by a power-off counts too. At two, the script replaces itself with `gnome-session` in the same login.
- **Requests** use the same FIFO as the Gamescope game mode; `desktop` also ends in GNOME.
- **`session_services.py`** adds the notification server, media keys (`XGrabKey` on the root window) and polkit agent. The overlay is therefore always on in this session.
- **Passwords** go from the GTK entry to `polkit_relay.py`, which runs on the host because polkit's helper socket is not visible in the sandbox. Never log its input. Tests must use a private system bus and a masked `/run/polkit`.
- **Flatpak permissions.** `build-flatpak.sh` adds the notification name to the Legacy manifest; both manifests can reach polkit.
- **Keyboard layout** is the system one (`localectl`), which Mutter reads by itself; GNOME's per-user layout does not apply.

## Launcher motion

`static/motion.js` decorates the global functions of `app.js` by name and contains no application logic: removing the script leaves navigation unchanged, and errors inside an animation are caught. It uses the Web Animations API with spring curves sampled into CSS `linear()`, so no library is needed. Animate `translate`, `scale` and `opacity` only, since themes own `transform`, and never move a carousel card horizontally: centering measures its position relative to the rail. Card growth and neighbour spacing must keep the theme's shared transition; the bounce is a separate `scale` pulse that starts once the selection rests.

`FEYORA_ENABLE_VULKAN_HUD_LAYER=1` selects the older renderer below, which is also used when a game is launched from FEYORA outside a Gamescope session.

## Linux game-frame HUD renderer

The Linux HUD is rendered in the game process: FEYORA injects its Vulkan layer and GLX hook into games it launches, and runs them in Gamescope when the HUD setting is enabled. The layer draws into the game's presented frame; the separate HUD host handles Guide input and panel actions and shares visibility/selection state with the renderer. No Steam overlay or per-title launch option is used.

If Steam or another launcher is already running outside Gamescope, a launch request may be forwarded to that existing client and the game can escape FEYORA's injected environment. FEYORA leaves the launch behavior intact and warns that the HUD is not guaranteed in that case. `run-gamescope.sh` leaves this renderer disabled by default.
