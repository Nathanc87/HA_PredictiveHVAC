"""Master control switch. Off leaves learning active and sends no climate commands."""
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError

from .configuration import configured_settings
from .entity import HVACEntity
from .validation import validate_control


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ControlSwitch(entry.runtime_data), SolarBypassSwitch(entry.runtime_data)])


class ControlSwitch(HVACEntity, SwitchEntity):
    _attr_name = "Climate control"
    _attr_icon = "mdi:thermostat-auto"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator):
        super().__init__(coordinator, "control_enabled")

    @property
    def available(self):
        # The master switch must be usable even if the forecast is unavailable.
        return True

    @property
    def is_on(self):
        return bool(configured_settings(self.coordinator.entry)["control_enabled"])

    async def async_turn_on(self, **kwargs):
        entry = self.coordinator.entry
        values = {**configured_settings(entry), "control_enabled": True}
        error = validate_control(self.hass, values)
        if error:
            raise HomeAssistantError(error[1])
        self.hass.config_entries.async_update_entry(entry, options={**entry.options, "control_enabled": True})
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        entry = self.coordinator.entry
        self.hass.config_entries.async_update_entry(entry, options={**entry.options, "control_enabled": False})
        self.async_write_ha_state()


class SolarBypassSwitch(HVACEntity, SwitchEntity):
    """Bypass external run permission without bypassing master control."""
    _attr_name = "Solar permission bypass"
    _attr_icon = "mdi:solar-power-variant"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator):
        super().__init__(coordinator, "solar_bypass")

    @property
    def available(self):
        return True

    @property
    def is_on(self):
        return bool(configured_settings(self.coordinator.entry)["solar_bypass"])

    async def _set(self, enabled):
        entry = self.coordinator.entry
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, "solar_bypass": enabled}
        )
        await self.coordinator.controller.async_tick()
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs):
        await self._set(True)

    async def async_turn_off(self, **kwargs):
        await self._set(False)
