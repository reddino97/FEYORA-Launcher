#!/bin/sh
# Eseguito da Gamescope: salva l'ambiente della sessione, che host.py ridara' ai giochi,
# e apre FEYORA nella sandbox.
umask 077
env -0 > "$FEYORA_HOST_ENVIRONMENT"
exec flatpak run --nosocket=wayland --env=GDK_BACKEND=x11 \
  --env=FEYORA_GAMESCOPE_SESSION=1 \
  "--env=FEYORA_GAMESCOPE_HUD_LAYER=$FEYORA_GAMESCOPE_HUD_LAYER" \
  "--env=FEYORA_HUD_STATE_PATH=$FEYORA_HUD_STATE_PATH" \
  "--env=FEYORA_HOST_ENVIRONMENT=$FEYORA_HOST_ENVIRONMENT" \
  "--env=FEYORA_DATA_DIR=$FEYORA_DATA_DIR" \
  "--env=FEYORA_GAMEMODE=${FEYORA_GAMEMODE:-0}" \
  "--env=FEYORA_GAMEMODE_ALONE=${FEYORA_GAMEMODE_ALONE:-0}" \
  "--env=XDG_SESSION_ID=${XDG_SESSION_ID:-}" \
  "$FEYORA_FLATPAK_ID"
