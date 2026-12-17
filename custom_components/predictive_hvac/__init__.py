"""Predictive HVAC: advisory thermal model, independent of HVAC power control."""
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.start import async_at_started

from .const import CARD_URL, PANEL_URL, PLATFORMS
from .coordinator import HVACCoordinator
from .panel import async_register_sidebar, register_commands
from .sources import source_changed

async def async_setup(hass, config):
    """Register the card, sidebar and authenticated panel commands."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(CARD_URL, str(Path(__file__).parent / "www" / "predictive-hvac-card.js"), False),
        StaticPathConfig(PANEL_URL, str(Path(__file__).parent / "www" / "predictive-hvac-panel.js"), False),
    ])
    register_commands(hass)
    await async_register_sidebar(hass)
    return True

async def async_setup_entry(hass, entry):
    coordinator = HVACCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_changed))

    # Custom integrations can be set up before their selected entities are
    # restored or ready. Listen for them appearing and for subsequent changes.
    source_keys = {entry.data[key]: key for key in ("indoor", "weather", "climate")}

    async def _async_source_changed(event):
        key = source_keys.get(event.data["entity_id"])
        if key and source_changed(key, event.data.get("old_state"), event.data.get("new_state")):
            await coordinator.async_request_refresh()

    async def _async_started(_hass):
        await coordinator.async_request_refresh()

    entry.async_on_unload(async_track_state_change_event(hass, list(source_keys), _async_source_changed))
    entry.async_on_unload(async_at_started(hass, _async_started))
    return True

async def _async_options_changed(hass, entry):
    await entry.runtime_data.async_request_refresh()

async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

async def async_remove_entry(hass, entry):
    """Remove only this entry's private learning storage."""
    from homeassistant.helpers.storage import Store
    from .const import DOMAIN
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
