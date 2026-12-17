"""Predictive HVAC: thermal learning and optional external-permission control."""
from pathlib import Path
from datetime import timedelta

from homeassistant.core import callback

from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.start import async_at_started

from .const import CARD_URL, PANEL_URL, PLATFORMS
from .coordinator import HVACCoordinator
from .controller import ClimateController
from .configuration import bound_sources, configured_settings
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
    controller = ClimateController(coordinator)
    coordinator.controller = controller
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_changed))

    source_keys = {entity_id: key for key, entity_id in coordinator.sources.items() if entity_id}

    async def _async_source_changed(event):
        key = source_keys.get(event.data["entity_id"])
        if key == "permission":
            # Permission-off must not wait for a new prediction.
            await controller.async_tick()
        elif key and source_changed(key, event.data.get("old_state"), event.data.get("new_state")):
            if key == "climate":
                await controller.async_tick()
            await coordinator.async_request_refresh()
            await controller.async_tick()

    async def _async_started(_hass):
        controller.active = True
        await coordinator.async_request_refresh()
        await controller.async_tick()

    async def _async_control_interval(_now):
        if not controller.lock.locked():
            await controller.async_tick()

    @callback
    def _disable_controller():
        controller.active = False

    entry.async_on_unload(_disable_controller)
    entry.async_on_unload(async_track_state_change_event(hass, list(source_keys), _async_source_changed))
    entry.async_on_unload(async_track_time_interval(hass, _async_control_interval, timedelta(seconds=15)))
    entry.async_on_unload(async_at_started(hass, _async_started))
    return True

async def _async_options_changed(hass, entry):
    coordinator = entry.runtime_data
    if bound_sources(configured_settings(entry)) != coordinator.sources:
        if coordinator.reload_pending:
            return
        coordinator.reload_pending = True
        coordinator.controller.active = False
        # Finish any in-flight persistent write before opening the new profile.
        async with coordinator.lock:
            pass
        await hass.config_entries.async_reload(entry.entry_id)
        return
    await coordinator.async_request_refresh()
    await coordinator.controller.async_tick()

async def async_unload_entry(hass, entry):
    controller = entry.runtime_data.controller
    controller.active = False
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unloaded:
        controller.active = True
    return unloaded

async def async_remove_entry(hass, entry):
    """Remove only this entry's private learning storage."""
    from homeassistant.helpers.storage import Store
    from .const import DOMAIN
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
