"""Optional HA climate control. All service calls are gated by policy and permission."""
from __future__ import annotations

import asyncio
import logging

from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .configuration import bound_sources, configured_settings
from .control_logic import decide, target_in_native_unit
from .model import celsius

_LOGGER = logging.getLogger(__name__)

class ClimateController:
    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.hass = coordinator.hass
        self.lock = asyncio.Lock()
        self.status = "Control disabled — learning only"
        self.last_command = None
        self.last_target = None
        self.active = False
        self._published = None

    @property
    def settings(self):
        return configured_settings(self.coordinator.entry)

    def _permission(self, settings):
        if not settings["permission"]:
            return "unknown"
        state = self.hass.states.get(settings["permission"])
        return state.state if state else "unknown"

    def _bound(self, settings):
        return self.active and bound_sources(settings) == self.coordinator.sources

    def snapshot(self):
        settings = self.settings
        return {
            "control_enabled": settings["control_enabled"],
            "permission_state": self._permission(settings),
            "control_status": self.status,
        }

    async def _call(self, service, climate_id, **data):
        async with asyncio.timeout(20):
            await self.hass.services.async_call("climate", service, {"entity_id": climate_id, **data}, blocking=True)

    def _can_run(self, climate_id):
        settings = self.settings
        return (self._bound(settings) and settings["control_enabled"]
                and settings["climate"] == climate_id and self._permission(settings) == "on")

    async def async_tick(self):
        try:
            await self._async_tick()
        finally:
            snapshot = self.snapshot()
            if self.active and self.coordinator.data is not None and snapshot != self._published:
                self._published = snapshot
                self.coordinator.async_update_listeners()

    async def _async_tick(self):
        if not self.active:
            return
        # Serialize service calls; a permission transition that arrives during
        # an action is queued, then rechecked before any subsequent action.
        async with self.lock:
            if not self.active:
                return
            settings = self.settings
            if not self._bound(settings):
                self.status = "Source configuration changing — control paused"
                return
            climate_id = settings["climate"]
            state = self.hass.states.get(climate_id)
            permission = self._permission(settings)
            if not settings["control_enabled"] or permission != "on":
                self.last_target = None
            now = dt_util.utcnow().timestamp()
            current = state.state if state else None
            elapsed = max(0, now - state.last_changed.timestamp()) if state else 0
            supported = state.attributes.get("hvac_modes", []) if state else []
            data = self.coordinator.data or {}
            inside = self.hass.states.get(settings["indoor"])
            valid_indoor = celsius(inside.state, inside.attributes.get("unit_of_measurement")) if inside else None
            ready = (self.coordinator.last_update_success and valid_indoor is not None
                     and data.get("indoor") is not None
                     and now - data.get("observed_at", 0) < 600)
            decision = decide(
                enabled=settings["control_enabled"], permission=permission,
                current=current, supported=supported, elapsed=elapsed,
                recommended=data.get("mode"), preferred=data.get("preferred_mode"), prediction_ready=ready,
                min_off_minutes=settings["minimum_off_minutes"], min_mode_minutes=settings["minimum_mode_minutes"],
            )
            self.status = decision.reason
            # Prevent repeated device commands while waiting for a state report.
            # An explicit permission-off command can bypass a prior start/change delay.
            if decision.action and self.last_command:
                last_at, last_action = self.last_command
                if now - last_at < 30 and (decision.action != "off" or last_action == "off"):
                    self.status = "Waiting for AC state confirmation"
                    return
            try:
                if decision.action == "off":
                    # Revalidate permission and master immediately before the write.
                    latest = self.settings
                    if self._bound(latest) and latest["control_enabled"] and self._permission(latest) == "off":
                        self.last_command = (now, "off")
                        await self._call("set_hvac_mode", climate_id, hvac_mode="off")
                    return
                if decision.action in ("start", "change"):
                    if not self._can_run(climate_id):
                        return
                    self.last_command = (now, decision.action)
                    await self._call("set_hvac_mode", climate_id, hvac_mode=decision.mode)
                    self.last_target = None
                    # Fan and swing are optional, and never sent unless supported.
                    for option, capability, service, argument in (
                        ("fan_mode", "fan_modes", "set_fan_mode", "fan_mode"),
                        ("swing_mode", "swing_modes", "set_swing_mode", "swing_mode"),
                    ):
                        value = settings[option]
                        if value and value in state.attributes.get(capability, []) and self._can_run(climate_id):
                            await self._call(service, climate_id, **{argument: value})
                # Only apply the setpoint on a confirmed running heat/cool mode.
                # A device may report the new mode slightly after the service returns.
                if (settings["apply_target"] and self._can_run(climate_id)
                    and ready and decision.mode in ("heat", "cool")):
                    fresh = self.hass.states.get(climate_id)
                    if fresh and fresh.state == decision.mode:
                        attrs = fresh.attributes
                        value = target_in_native_unit(data.get("target"), self.hass.config.units.temperature_unit,
                                                      attrs.get("min_temp"), attrs.get("max_temp"),
                                                      attrs.get("target_temp_step"))
                        if value is not None and "temperature" in attrs and self.last_target != (decision.mode, value):
                            # Do not override user-adjusted setpoint repeatedly while
                            # the target/mode is unchanged. Apply once per cycle.
                            reported = attrs.get("temperature")
                            self.last_target = (decision.mode, value)
                            if reported != value:
                                try:
                                    await self._call("set_temperature", climate_id, temperature=value)
                                except Exception:
                                    self.last_target = None
                                    raise
            except (TimeoutError, HomeAssistantError, ValueError) as err:
                self.status = f"Climate command failed: {str(err)[:180]}"
                _LOGGER.warning("HVAC control: %s", err)
