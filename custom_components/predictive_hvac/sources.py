"""Relevant source changes for debounced live refreshes."""

def source_signature(key, state):
    """Ignore unrelated attribute changes, but detect availability and unit changes."""
    if state is None:
        return None
    attributes = state.attributes
    if key in ("indoor", "outdoor_sensor"):
        return state.state, attributes.get("unit_of_measurement")
    if key == "weather":
        return state.state, attributes.get("temperature"), attributes.get("temperature_unit")
    if key == "climate":
        return state.state, attributes.get("hvac_action")
    return None


def source_changed(key, old_state, new_state):
    return source_signature(key, old_state) != source_signature(key, new_state)
