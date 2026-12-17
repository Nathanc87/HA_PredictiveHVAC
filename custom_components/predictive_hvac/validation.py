"""Server-side validation for both panel configuration and HA options flows."""
from homeassistant.helpers import entity_registry as er

from .configuration import SOURCE_KEYS, configured_settings
from .adaptive import valid_adaptive_options
from .const import DOMAIN


def validate_sources(hass, entry, values):
    for key, domain in (("indoor", "sensor"), ("weather", "weather"), ("climate", "climate")):
        entity_id = values.get(key, "")
        state = hass.states.get(entity_id)
        if not entity_id.startswith(domain + ".") or state is None:
            return "entity_missing", f"Select an existing {key} entity"
        registered = er.async_get(hass).async_get(entity_id)
        if registered and registered.platform == DOMAIN:
            return "recursive_source", "Select an original temperature sensor, not a Predictive HVAC sensor"
    for other in hass.config_entries.async_entries(DOMAIN):
        if (entry is None or other.entry_id != entry.entry_id) and configured_settings(other).get("climate") == values["climate"]:
            return "duplicate_climate", "That climate entity is already assigned to another Predictive HVAC entry"
    return None


def validate_control(hass, values):
    if not valid_adaptive_options(values):
        return "invalid_adaptive", "Fan thresholds must increase by at least 0.2 °C; check the adaptation limits"
    permission = values.get("permission", "")
    if permission:
        if not permission.startswith(("binary_sensor.", "input_boolean.", "switch.")) or hass.states.get(permission) is None:
            return "invalid_permission", "Choose an existing binary sensor, input boolean or switch"
        registered = er.async_get(hass).async_get(permission)
        if registered and registered.platform == DOMAIN:
            return "invalid_permission", "Use an external permission entity, not a Predictive HVAC entity"
    if values.get("control_enabled"):
        if not permission:
            return "invalid_permission", "A permission entity is required before enabling control"
        climate = hass.states.get(values["climate"])
        modes = climate.attributes.get("hvac_modes", []) if climate else []
        if not all(mode in modes for mode in ("off", "heat", "cool")):
            return "unsupported_climate", "Climate control requires off, heat and cool HVAC modes"
    climate = hass.states.get(values["climate"])
    for key, capability in (("fan_mode", "fan_modes"), ("swing_mode", "swing_modes")):
        if values.get(key) and (not climate or values[key] not in climate.attributes.get(capability, [])):
            return "unsupported_option", f"The selected climate does not support {key.replace('_', ' ')} {values[key]}"
    return None
