"""Adaptive actuator policy; independent of the predictive heat/cool model.

Temperature calculations use Celsius. The native device setpoint is quantized
separately and never exceeds the configured trim or device limits.
"""
from __future__ import annotations

from math import ceil, exp, floor, isfinite

FAN_LEVELS = ("quiet", "low", "medium", "high")
ADAPTIVE_DEFAULTS = {
    "adaptive_fan": False,
    "fan_low_delta": 0.4,
    "fan_medium_delta": 1.0,
    "fan_high_delta": 2.0,
    "adaptive_setpoint": False,
    "setpoint_gain": 0.75,
    "setpoint_max_trim": 4.0,
    "adaptive_interval_minutes": 3,
}
FAN_HYSTERESIS = 0.15
OFFSET_TIME_CONSTANT = 600  # seconds


def valid_adaptive_options(values):
    """Validate numerical settings from every configuration endpoint."""
    numeric = {
        "fan_low_delta": (0.1, 3.0),
        "fan_medium_delta": (0.2, 5.0),
        "fan_high_delta": (0.3, 8.0),
        "setpoint_gain": (0.0, 2.0),
        "setpoint_max_trim": (1.0, 6.0),
        "adaptive_interval_minutes": (2, 30),
    }
    try:
        for key, (low, high) in numeric.items():
            v = float(values[key])
            if not isfinite(v) or not low <= v <= high:
                return False
        return (values["fan_medium_delta"] - values["fan_low_delta"] >= 0.2 - 1e-9
                and values["fan_high_delta"] - values["fan_medium_delta"] >= 0.2 - 1e-9)
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def directional_demand(room, target, mode):
    """Only accelerate the fan when further away in the selected direction."""
    if mode == "cool":
        return max(0.0, room - target)
    if mode == "heat":
        return max(0.0, target - room)
    return 0.0


def fan_tier(demand, thresholds, previous=None, hysteresis=FAN_HYSTERESIS):
    """Apply hysteresis around fan thresholds, including multi-level changes."""
    if previous is None:
        return sum(demand >= threshold for threshold in thresholds)
    tier = max(0, min(3, previous))
    while tier < 3 and demand >= thresholds[tier] + hysteresis:
        tier += 1
    while tier > 0 and demand < thresholds[tier - 1] - hysteresis:
        tier -= 1
    return tier


def supported_fan(tier, supported, fallback=""):
    """Use the closest advertised standard speed, never send an invented mode."""
    names = {str(value).lower(): value for value in supported or []}
    candidates = [(abs(index - tier), index, names[name])
                  for index, name in enumerate(FAN_LEVELS) if name in names]
    if candidates:
        return min(candidates)[2]
    if "auto" in names:
        return names["auto"]
    return names.get(str(fallback).lower())


def smooth_offset(previous, measured, elapsed, bound):
    """Low-pass filter the AC sensor minus the independent room sensor."""
    if measured is None:
        return None
    measured = min(bound, max(-bound, measured))
    if previous is None:
        return measured
    alpha = 1.0 - exp(-max(0, elapsed) / OFFSET_TIME_CONSTANT)
    return max(-bound, min(bound, previous + alpha * (measured - previous)))


def adaptive_setpoint(room, target, offset, gain, max_trim):
    """Reference thermostat in room coordinates, plus proportional feedback.

    With room=25, target=25 and AC sensor=28 the compensated setpoint is 28.
    If room is hotter, lower the setpoint; if room is colder, raise it.
    This works symmetrically for cooling and heating, including overshoot.
    """
    raw = target + (offset or 0.0) - gain * (room - target)
    return min(target + max_trim, max(target - max_trim, raw))


def _native(celsius, unit):
    if unit in ("°F", "F"):
        return celsius * 9 / 5 + 32
    if unit in ("K", "°K"):
        return celsius + 273.15
    if unit in ("°C", "C", None):
        return celsius
    raise ValueError("Unsupported temperature unit")


def quantized_setpoint(desired_c, target_c, trim_c, unit, minimum, maximum, step,
                       previous=None):
    """Quantize within both the absolute trim and the actual device lattice.

    A small deadband around the previous device step avoids whole-degree
    toggling when the calculated setpoint is near a rounding boundary.
    """
    try:
        lo, hi, increment = float(minimum), float(maximum), float(step or 1)
        desired = _native(desired_c, unit)
        low_limit = max(lo, _native(target_c - trim_c, unit))
        high_limit = min(hi, _native(target_c + trim_c, unit))
        if not all(isfinite(v) for v in (lo, hi, increment, desired, low_limit, high_limit)):
            return None
        if increment <= 0 or low_limit > high_limit:
            return None
        first = ceil((low_limit - lo) / increment - 1e-8)
        last = floor((high_limit - lo) / increment + 1e-8)
        if first > last:
            return None
        index = min(last, max(first, floor((desired - lo) / increment + .5 + 1e-8)))
        if previous is not None:
            prev_index = round((previous - lo) / increment)
            # Retain only a valid, in-range previous command.
            margin = .15 * (1.8 if unit in ("°F", "F") else 1.0)
            if (first <= prev_index <= last and abs(previous - (lo + prev_index * increment)) < 1e-6
                    and abs(desired - previous) <= increment / 2 + margin):
                index = prev_index
        return round(lo + index * increment, 3)
    except (ValueError, TypeError, OverflowError):
        return None


def predictive_demand(indoor, target, mode, forecast, comfort_min, comfort_max):
    """Forecast-aware actuator demand in degrees C.

    The displayed projection assumes HVAC is OFF. Use only the near-term
    portion to avoid overreacting to the four-hour no-HVAC projection.
    A forecast adds demand only in the direction of the current HVAC mode.
    When the room is inside the comfort band, modest preconditioning is allowed
    before a predicted boundary crossing.
    """
    current = directional_demand(indoor, target, mode)
    if mode not in ("heat", "cool"):
        return current, 0.0
    if not forecast:
        return current, 0.0
    projected = []
    for key, weight in (("predicted_1h", 0.65), ("predicted_2h", 0.35)):
        try:
            value = float(forecast.get(key))
            if not isfinite(value) or not -20 <= value <= 65:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        if mode == "cool":
            risk = max(0.0, value - comfort_max)
            # Only anticipate warming, not a forecast already improving.
            trend = max(0.0, value - indoor)
        else:
            risk = max(0.0, comfort_min - value)
            trend = max(0.0, indoor - value)
        projected.append(weight * min(2.0, risk, trend + max(0.0, current)))
    # Never allow a distant no-HVAC projection to dominate current feedback.
    boost = min(1.0, sum(projected))
    return current + boost, boost
