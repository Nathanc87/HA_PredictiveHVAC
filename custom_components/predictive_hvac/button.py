"""Local history maintenance actions."""
from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError
from .configuration import configured_settings
from .entity import HVACEntity

async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([HVACButton(c, "import", "Import legacy CSV", "mdi:file-import"),
                        HVACButton(c, "export", "Export learning CSV", "mdi:file-export"),
                        ComfortShiftButton(c, "cooler", "Cooler", "mdi:thermometer-minus"),
                        ComfortShiftButton(c, "warmer", "Warmer", "mdi:thermometer-plus")])

class HVACButton(HVACEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, key, name, icon):
        super().__init__(coordinator, key)
        self.key = key
        self._attr_name = name
        self._attr_icon = icon

    async def async_press(self):
        if self.key == "import":
            await self.coordinator.async_import()
        else:
            await self.coordinator.async_export()



class ComfortShiftButton(HVACEntity, ButtonEntity):
    """Shift both comfort limits without changing the width of the range."""

    def __init__(self, coordinator, key, name, icon):
        super().__init__(coordinator, key)
        self._attr_name = name
        self._attr_icon = icon
        self._direction = -1 if key == "cooler" else 1

    async def async_press(self):
        entry = self.coordinator.entry
        settings = configured_settings(entry)
        step = self._direction * 0.5
        lower = round(settings["comfort_min"] + step, 2)
        upper = round(settings["comfort_max"] + step, 2)
        # Match the limits of the existing Comfort minimum/maximum entities.
        if lower < 16 or upper > 30:
            raise HomeAssistantError("Comfort range must remain between 16 and 30 °C")
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, "comfort_min": lower, "comfort_max": upper}
        )
        await self.coordinator.async_request_refresh()
        await self.coordinator.controller.async_tick()
