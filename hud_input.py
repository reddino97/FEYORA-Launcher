"""Select an XInput device without assuming the pad occupies slot zero."""


def select_controller(read_state, combo, preferred=None):
    connected = []
    for slot in range(4):
        state = read_state(slot)
        if state is not None:
            connected.append((slot, state))
    for slot, state in connected:
        if state.Gamepad.wButtons & combo == combo:
            return slot, state
    for slot, state in connected:
        if slot == preferred:
            return slot, state
    return connected[0] if connected else (None, None)


def request_overlay(mode, native_toggle, gamebar_toggle):
    # Keep FEYORA's native HUD as the requested surface in every mode.
    # Xbox mode changes coexistence/focus behavior, not the selected UI.
    native_toggle()
