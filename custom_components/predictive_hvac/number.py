"""Editable comfort settings exposed on normal Lovelace dashboards."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from .entity import HVACEntity

async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([
        HVACNumber(c, "comfort_min", "Comfort minimum", 16, 30, 0.5, "°C"),
        HVACNumber(c, "comfort_max", "Comfort maximum", 16, 30, 0.5, "°C"),
        HVACNumber(c, "horizon", "Prediction horizon", 1, 4, 1, "h"),
        HVACNumber(c, "prediction_margin", "Prediction margin", 0, 2, 0.05, "°C"),
    ])

class HVACNumber(HVACEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, key, name, minimum, maximum, step, unit):
        super().__init__(coordinator, key)
        self.key = key
        self._attr_name = name
        self._attr_native_min_value = minimum
        self._attr_native_max_value = maximum
        self._attr_native_step = step
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self):
        return self.coordinator.settings[self.key]

    async def async_set_native_value(self, value):
        settings = {**self.coordinator.settings, self.key: value}
        if not self.native_min_value <= value <= self.native_max_value:
            raise HomeAssistantError("Value outside allowed limits")
        if settings["comfort_max"] - settings["comfort_min"] < 0.5:
            raise HomeAssistantError("Comfort maximum must be at least 0.5 °C above minimum")
        entry = self.coordinator.entry
        self.hass.config_entries.async_update_entry(entry, options={**entry.options, self.key: value})
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
