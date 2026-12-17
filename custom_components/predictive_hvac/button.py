"""Local history maintenance actions."""
from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from .entity import HVACEntity

async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities([HVACButton(c, "import", "Import legacy CSV", "mdi:file-import"),
                        HVACButton(c, "export", "Export learning CSV", "mdi:file-export")])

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
