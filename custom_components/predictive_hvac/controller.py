"""Optional HA climate control with permission-gated adaptive actuators."""
from __future__ import annotations

import asyncio
import logging
from time import monotonic

from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .adaptive import (ADAPTIVE_DEFAULTS, adaptive_setpoint, directional_demand,
                       fan_tier, predictive_demand, quantized_setpoint, smooth_offset, supported_fan)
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
        self.permission_off_since = None
        self.power_gate = False
        self.power_pending = None
        self.power_pending_since = None
        self.power_gate_signature = None
        self.active = False
        self._published = None
        self._reset_actuators()

    def _reset_actuators(self):
        self.session_mode = None
        self.last_target = None
        self.last_fixed_fan = None
        self.last_swing = None
        self.last_fan_at = None
        self.last_setpoint_at = None
        self.last_adaptive_target = None
        self.fan_level = None
        self.offset = None
        self.offset_at = None
        self.adaptive_signature = None
        self.desired_fan = None
        self.desired_setpoint = None
        self.forecast_boost = 0.0

    @property
    def settings(self):
        return configured_settings(self.coordinator.entry)

    @property
    def _unit(self):
        return self.hass.config.units.temperature_unit

    def _permission(self, settings):
        """Power export permission with independent ON/OFF dwell and hysteresis."""
        if settings["permission_type"] != "power":
            if not settings["permission"]:
                return "unknown"
            state = self.hass.states.get(settings["permission"])
            return state.state if state else "unknown"
        signature = tuple(settings[key] for key in (
            "power_sensor", "power_on_w", "power_off_w",
            "power_on_minutes", "power_off_minutes"))
        if signature != self.power_gate_signature:
            self.power_gate_signature = signature
            self.power_gate = False
            self.power_pending = None
            self.power_pending_since = None
        entity = self.hass.states.get(settings["power_sensor"])
        try:
            watts = float(entity.state)
            if not -float("inf") < watts < float("inf"):
                raise ValueError("Nonfinite power")
            if entity.attributes.get("unit_of_measurement") == "kW":
                watts *= 1000
        except (AttributeError, TypeError, ValueError):
            self.power_pending = None
            self.power_pending_since = None
            return "unknown"
        # Export is positive. Between the thresholds, retain the current gate.
        desired = (watts >= settings["power_on_w"] if not self.power_gate
                   else watts > settings["power_off_w"])
        now = monotonic()
        if desired == self.power_gate:
            self.power_pending = None
            self.power_pending_since = None
        else:
            if self.power_pending != desired:
                self.power_pending = desired
                self.power_pending_since = now
            dwell = (settings["power_on_minutes"] if desired
                     else settings["power_off_minutes"]) * 60
            if now - self.power_pending_since >= dwell:
                self.power_gate = desired
                self.power_pending = None
                self.power_pending_since = None
        return "on" if self.power_gate else "off"

    def _effective_permission(self, settings):
        return "on" if settings["solar_bypass"] else self._permission(settings)

    def _delayed_permission(self, settings):
        """Binary mode uses the legacy OFF delay; power mode has its own dwell."""
        raw = self._effective_permission(settings)
        if raw != "off":
            self.permission_off_since = None
            return raw, None
        if settings["permission_type"] == "power":
            return "off", None
        now = monotonic()
        if self.permission_off_since is None:
            self.permission_off_since = now
        remaining = max(0.0, settings["permission_off_delay_minutes"] * 60
                        - (now - self.permission_off_since))
        return ("on" if remaining > 0 else "off"), remaining

    def _bound(self, settings):
        return self.active and bound_sources(settings) == self.coordinator.sources

    def snapshot(self):
        settings = self.settings
        climate = self.hass.states.get(settings["climate"])
        attrs = climate.attributes if climate and climate.state not in ("unknown", "unavailable") else {}
        return {
            "control_enabled": settings["control_enabled"],
            "permission_state": self._permission(settings),
            "effective_permission": self._effective_permission(settings),
            "solar_bypass": settings["solar_bypass"],
            "permission_type": settings["permission_type"],
            "control_status": self.status,
            "adaptive_fan": settings["adaptive_fan"],
            "adaptive_setpoint": settings["adaptive_setpoint"],
            "actual_ac_temperature": celsius(attrs.get("current_temperature"), self._unit),
            "actual_ac_setpoint": celsius(attrs.get("temperature"), self._unit),
            "actual_fan_mode": attrs.get("fan_mode"),
            "desired_ac_setpoint": self.desired_setpoint,
            "desired_fan_mode": self.desired_fan,
            "forecast_cooling_heating_boost": round(self.forecast_boost, 2),
            "ac_temperature_offset": round(self.offset, 2) if self.offset is not None else None,
        }

    async def _call(self, service, climate_id, **data):
        async with asyncio.timeout(20):
            await self.hass.services.async_call("climate", service, {"entity_id": climate_id, **data}, blocking=True)

    def _can_run(self, climate_id):
        settings = self.settings
        return (self._bound(settings) and settings["control_enabled"]
                and settings["climate"] == climate_id and self._delayed_permission(settings)[0] == "on")

    def _can_apply(self, climate_id, mode, settings):
        fresh = self.hass.states.get(climate_id)
        # Recheck permission, mode and settings immediately before each write.
        return (self._can_run(climate_id) and self.settings == settings
                and fresh is not None and fresh.state == mode)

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
        async with self.lock:
            if not self.active:
                return
            settings = self.settings
            if not self._bound(settings):
                self.status = "Source configuration changing — control paused"
                self._reset_actuators()
                return
            climate_id = settings["climate"]
            state = self.hass.states.get(climate_id)
            permission, permission_delay_remaining = self._delayed_permission(settings)
            now = dt_util.utcnow().timestamp()
            current = state.state if state else None
            if (not settings["control_enabled"] or permission != "on"
                    or current not in ("heat", "cool", "auto", "heat_cool")):
                self._reset_actuators()
            elapsed = max(0, now - state.last_changed.timestamp()) if state else 0
            supported = state.attributes.get("hvac_modes", []) if state else []
            data = self.coordinator.data or {}
            inside = self.hass.states.get(settings["indoor"])
            valid_indoor = celsius(inside.state, inside.attributes.get("unit_of_measurement")) if inside else None
            ready = (self.coordinator.last_update_success and valid_indoor is not None
                     and data.get("indoor") is not None
                     and now - (data.get("observed_at") or 0) < 600)
            decision = decide(
                enabled=settings["control_enabled"], permission=permission,
                current=current, supported=supported, elapsed=elapsed,
                recommended=data.get("mode"), preferred=data.get("preferred_mode"), prediction_ready=ready,
                min_off_minutes=settings["minimum_off_minutes"], min_mode_minutes=settings["minimum_mode_minutes"],
            )
            self.status = (f"Solar permission off — shutdown in {int(permission_delay_remaining + 0.999)}s"
                           if permission_delay_remaining is not None and permission_delay_remaining > 0
                           else decision.reason)
            if not ready:
                self.desired_setpoint = None
                self.desired_fan = None

            # An explicit permission-off command bypasses prior start/change delay.
            if decision.action and self.last_command:
                last_at, last_action = self.last_command
                if now - last_at < 30 and (decision.action != "off" or last_action == "off"):
                    self.status = "Waiting for AC state confirmation"
                    return
            try:
                if decision.action == "off":
                    latest = self.settings
                    if (self._bound(latest) and latest["control_enabled"]
                            and self._delayed_permission(latest)[0] == "off"):
                        self.last_command = (now, "off")
                        await self._call("set_hvac_mode", climate_id, hvac_mode="off")
                    return
                if decision.action in ("start", "change"):
                    if not self._can_run(climate_id):
                        return
                    self.last_command = (now, decision.action)
                    await self._call("set_hvac_mode", climate_id, hvac_mode=decision.mode)
                    self._reset_actuators()
                # Wait for the AC to confirm the selected mode before
                # applying a thermostat/fan command.
                if not ready or decision.mode not in ("heat", "cool", "auto", "heat_cool"):
                    return
                if self._can_apply(climate_id, decision.mode, settings):
                    if decision.mode in ("auto", "heat_cool"):
                        await self._async_auto_comfort(climate_id, settings)
                    else:
                        await self._async_actuate(climate_id, decision.mode, settings, valid_indoor)
            except (TimeoutError, HomeAssistantError, ValueError) as err:
                self.status = f"Climate command failed: {str(err)[:180]}"
                _LOGGER.warning("HVAC control: %s", err)

    async def _async_auto_comfort(self, climate_id, settings):
        """In stable comfort, hold Auto at the AC's own sensed temperature.

        Never change setpoint when AC temperature is unavailable. This
        prevents stale values or unsupported climate attributes causing
        arbitrary setpoint commands.
        """
        state = self.hass.states.get(climate_id)
        if state is None or state.state not in ("auto", "heat_cool"):
            return
        attrs = state.attributes
        sensed = celsius(attrs.get("current_temperature"), self._unit)
        if sensed is None:
            self.desired_setpoint = None
            self.desired_fan = None
            self.status = "Auto comfort — waiting for AC temperature"
            return
        value = target_in_native_unit(
            sensed, self._unit, attrs.get("min_temp"),
            attrs.get("max_temp"), attrs.get("target_temp_step")
        )
        self.desired_setpoint = celsius(value, self._unit) if value is not None else None
        self.desired_fan = None
        self.forecast_boost = 0.0
        if value is None:
            return
        # Some heat_cool devices use two temperature bounds rather than a
        # single temperature. Preserve their existing band width around the
        # sensed AC temperature when this is the only supported interface.
        dual = (state.state == "heat_cool" and "temperature" not in attrs
                and attrs.get("target_temp_low") is not None
                and attrs.get("target_temp_high") is not None)
        if "temperature" not in attrs and not dual:
            return
        if dual:
            lower = float(attrs["target_temp_low"])
            upper = float(attrs["target_temp_high"])
            if upper < lower:
                return
            half = (upper - lower) / 2
            low_target = target_in_native_unit(sensed - half, self._unit,
                attrs.get("min_temp"), attrs.get("max_temp"), attrs.get("target_temp_step"))
            high_target = target_in_native_unit(sensed + half, self._unit,
                attrs.get("min_temp"), attrs.get("max_temp"), attrs.get("target_temp_step"))
            if low_target is None or high_target is None:
                return
        now = monotonic()
        interval = settings["adaptive_interval_minutes"] * 60
        needs_update = ((attrs.get("target_temp_low") != low_target or
                         attrs.get("target_temp_high") != high_target) if dual
                        else attrs.get("temperature") != value)
        if (needs_update
                and (self.last_setpoint_at is None or now - self.last_setpoint_at >= interval)
                and self._can_apply(climate_id, state.state, settings)):
            self.last_setpoint_at = now
            if dual:
                await self._call("set_temperature", climate_id,
                                 target_temp_low=low_target, target_temp_high=high_target)
            else:
                await self._call("set_temperature", climate_id, temperature=value)

    async def _async_actuate(self, climate_id, mode, settings, indoor):
        """Calculate and update secondary controls, but never change power/mode."""
        if self.session_mode != mode:
            self._reset_actuators()
            self.session_mode = mode
        signature = tuple(settings[key] for key in ADAPTIVE_DEFAULTS)
        if self.adaptive_signature != signature:
            self.last_fan_at = self.last_setpoint_at = None
            self.fan_level = self.last_adaptive_target = None
            self.offset = self.offset_at = None
            self.last_fixed_fan = self.last_target = None
            self.adaptive_signature = signature

        fresh = self.hass.states.get(climate_id)
        if fresh is None or fresh.state != mode:
            return
        attrs = fresh.attributes
        target = (settings["comfort_min"] + settings["comfort_max"]) / 2
        now = monotonic()
        interval = settings["adaptive_interval_minutes"] * 60
        demand, self.forecast_boost = predictive_demand(
            indoor, target, mode, self.coordinator.data or {},
            settings["comfort_min"], settings["comfort_max"]
        )

        if settings["adaptive_fan"]:
            thresholds = tuple(settings[key] for key in ("fan_low_delta", "fan_medium_delta", "fan_high_delta"))
            self.fan_level = fan_tier(demand, thresholds, self.fan_level)
            self.desired_fan = supported_fan(self.fan_level, attrs.get("fan_modes", []), settings["fan_mode"])
        else:
            self.desired_fan = settings["fan_mode"] or None
            if not self.desired_fan:
                self.last_fixed_fan = None

        if settings["apply_target"]:
            if settings["adaptive_setpoint"]:
                ac_temp = celsius(attrs.get("current_temperature"), self._unit)
                measured = ac_temp - indoor if ac_temp is not None else None
                self.offset = smooth_offset(self.offset, measured, now - self.offset_at if self.offset_at else 0,
                                            settings["setpoint_max_trim"])
                self.offset_at = now
                desired_c = adaptive_setpoint(indoor, target, self.offset, settings["setpoint_gain"],
                                              settings["setpoint_max_trim"])
                # Anticipate near-term warming/cooling without ignoring the
                # room thermostat or exceeding the configured trim.
                correction = min(1.0, self.forecast_boost * 0.75)
                desired_c += (-correction if mode == "cool" else correction)
                value = quantized_setpoint(desired_c, target, settings["setpoint_max_trim"], self._unit,
                                           attrs.get("min_temp"), attrs.get("max_temp"), attrs.get("target_temp_step"),
                                           self.last_adaptive_target)
            else:
                self.offset = self.offset_at = None
                value = target_in_native_unit(target, self._unit, attrs.get("min_temp"),
                                              attrs.get("max_temp"), attrs.get("target_temp_step"))
            self.desired_setpoint = celsius(value, self._unit)
        else:
            self.offset = self.offset_at = None
            self.desired_setpoint = None
            self.last_target = self.last_adaptive_target = self.last_setpoint_at = None
            value = None

        # Apply the thermostat first. Unlike fixed mode, adaptive mode adjusts
        # over time; it remains rate-limited independently of fan changes.
        if value is not None and "temperature" in attrs and self._can_apply(climate_id, mode, settings):
            if settings["adaptive_setpoint"]:
                due = self.last_setpoint_at is None or now - self.last_setpoint_at >= interval
                if attrs.get("temperature") == value:
                    self.last_adaptive_target = value
                elif due:
                    self.last_setpoint_at = now
                    await self._call("set_temperature", climate_id, temperature=value)
                    self.last_adaptive_target = value
            elif self.last_target != (mode, value):
                if attrs.get("temperature") != value:
                    await self._call("set_temperature", climate_id, temperature=value)
                self.last_target = (mode, value)

        if self.desired_fan and self.desired_fan in attrs.get("fan_modes", []) and self._can_apply(climate_id, mode, settings):
            if settings["adaptive_fan"]:
                due = self.last_fan_at is None or now - self.last_fan_at >= interval
                if due and attrs.get("fan_mode") != self.desired_fan:
                    self.last_fan_at = now
                    await self._call("set_fan_mode", climate_id, fan_mode=self.desired_fan)
            elif self.last_fixed_fan != self.desired_fan:
                if attrs.get("fan_mode") != self.desired_fan:
                    await self._call("set_fan_mode", climate_id, fan_mode=self.desired_fan)
                self.last_fixed_fan = self.desired_fan

        swing = settings["swing_mode"]
        if not swing:
            self.last_swing = None
        if (swing and swing != self.last_swing and swing in attrs.get("swing_modes", [])
                and self._can_apply(climate_id, mode, settings)):
            if attrs.get("swing_mode") != swing:
                await self._call("set_swing_mode", climate_id, swing_mode=swing)
            self.last_swing = swing
