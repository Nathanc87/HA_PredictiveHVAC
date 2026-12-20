"""Server-side validation for both panel configuration and HA options flows."""
from homeassistant.helpers import entity_registry as er

from .configuration import MAX_WEATHER_SOURCES, configured_settings, normalize_sources
from .adaptive import valid_adaptive_options
from .const import DOMAIN


def validate_sources(hass, entry, values):
    sources = normalize_sources(values)
    weather = sources["weather_entities"]
    if not 1 <= len(weather) <= MAX_WEATHER_SOURCES or sources["weather_strategy"] not in ("average", "priority"):
        return "invalid_weather", f"Select 1–{MAX_WEATHER_SOURCES} weather entities and a valid combination strategy"
    if sources["outdoor_sensor"] and sources["outdoor_sensor"] == sources["indoor"]:
        return "duplicate_temperature", "Indoor and outdoor measurement sensors must be different"
    entities = [(sources["indoor"], "sensor"), (sources["climate"], "climate")]
    entities.extend((entity_id, "weather") for entity_id in weather)
    if sources["outdoor_sensor"]:
        entities.append((sources["outdoor_sensor"], "sensor"))
    for entity_id, domain in entities:
        state = hass.states.get(entity_id)
        if not entity_id.startswith(domain + ".") or state is None:
            return "entity_missing", f"Select an existing {domain} entity"
        if entity_id == sources["outdoor_sensor"] and not (
            state.attributes.get("device_class") == "temperature"
            or state.attributes.get("unit_of_measurement") in ("°C", "°F", "K", "C", "F", "°K")
        ):
            return "invalid_outdoor", "Select a temperature sensor for outdoor measurement"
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
    kind = values.get("permission_type", "binary")
    if kind not in ("binary", "power"):
        return "invalid_permission", "Choose binary or solar export power permission"
    if kind == "power":
        sensor = values.get("power_sensor", "")
        state = hass.states.get(sensor)
        if not sensor.startswith("sensor.") or state is None:
            return "invalid_permission", "Select an existing solar export power sensor"
        registered = er.async_get(hass).async_get(sensor)
        if registered and registered.platform == DOMAIN:
            return "invalid_permission", "Power permission must use an external sensor"
        if state.attributes.get("unit_of_measurement") not in ("W", "kW"):
            return "invalid_permission", "Power sensor must report W or kW"
        if float(values["power_on_w"]) <= float(values["power_off_w"]):
            return "invalid_permission", "ON threshold must exceed OFF threshold"
        if any(not 0 <= float(values[key]) <= 60 for key in ("power_on_minutes", "power_off_minutes")):
            return "invalid_permission", "Power timers must be 0–60 minutes"
    permission = values.get("permission", "")
    if permission:
        if not permission.startswith(("binary_sensor.", "input_boolean.", "switch.")) or hass.states.get(permission) is None:
            return "invalid_permission", "Choose an existing binary sensor, input boolean or switch"
        registered = er.async_get(hass).async_get(permission)
        if registered and registered.platform == DOMAIN:
            return "invalid_permission", "Use an external permission entity, not a Predictive HVAC entity"
    if values.get("control_enabled"):
        if kind == "binary" and not permission:
            return "invalid_permission", "A binary permission entity is required before enabling control"
        climate = hass.states.get(values["climate"])
        modes = climate.attributes.get("hvac_modes", []) if climate else []
        if not all(mode in modes for mode in ("off", "heat", "cool")):
            return "unsupported_climate", "Climate control requires off, heat and cool HVAC modes"
    climate = hass.states.get(values["climate"])
    for key, capability in (("fan_mode", "fan_modes"), ("swing_mode", "swing_modes")):
        if values.get(key) and (not climate or values[key] not in climate.attributes.get(capability, [])):
            return "unsupported_option", f"The selected climate does not support {key.replace('_', ' ')} {values[key]}"
    return None
