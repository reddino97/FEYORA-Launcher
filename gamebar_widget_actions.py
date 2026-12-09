"""Stable action IDs shared by the Game Bar URI dispatcher and HUD host."""

GAMEBAR_WIDGET_ACTIONS = {
    1: "magpie_toggle",
    2: "magpie_open",
    3: "magpie_install",
    4: "magpie_info",
    5: "magpie_previous_mode",
    6: "magpie_next_mode",
    7: "magpie_remember",
    10: "performance_osd",
    11: "presentmon_install",
    12: "taskmgr",
    20: "volume_up",
    21: "volume_down",
    22: "volume_mute",
    23: "sndvol",
    24: "audio_settings",
    25: "spotify_prev",
    26: "spotify_toggle",
    27: "spotify_next",
    30: "discord_connect",
    31: "discord_refresh",
    32: "discord_open",
    40: "snip",
    41: "screenshots",
    50: "launcher",
    51: "window_switcher",
    52: "gamebar_settings",
    53: "close",
    54: "scaling_models",
    55: "discord_social",
}

GAMEBAR_WIDGET_ACTION_IDS = {action: code for code, action in GAMEBAR_WIDGET_ACTIONS.items()}
GAMEBAR_WIDGET_MAGPIE_MODE_BASE = 1000
