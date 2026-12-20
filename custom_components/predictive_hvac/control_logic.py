"""Pure permission-based HVAC policy. Solar availability is an external input."""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Decision:
    action: str | None
    mode: str | None
    reason: str


def decide(*, enabled, permission, current, supported, elapsed, recommended, preferred,
           prediction_ready, min_off_minutes, min_mode_minutes):
    """Permission off always overrides predictive recommendations and mode holds.

    An unknown permission pauses control; it is not a positive permission.
    The integration does not decide when solar energy is available.
    """
    if not enabled:
        return Decision(None, None, "Control disabled — learning only")
    if current in (None, "unknown", "unavailable"):
        return Decision(None, None, "Climate entity unavailable")
    if permission not in ("on", "off"):
        return Decision(None, None, "Permission unavailable — control paused")
    if permission == "off":
        if current == "off":
            return Decision(None, None, "Permission off — AC off")
        if "off" not in supported:
            return Decision(None, None, "AC does not advertise off mode")
        return Decision("off", "off", "Permission off — stop AC")
    if not prediction_ready or preferred not in ("heat", "cool", "auto"):
        return Decision(None, None, "Waiting for a valid recommendation")
    # Auto is used only for stable comfort and only if the AC advertises it.
    # A device without Auto keeps its existing Heat/Cool mode in idle.
    wanted = ("auto" if recommended == "idle" and "auto" in supported
              else recommended if recommended in ("heat", "cool") else preferred)
    if wanted == "auto" and "auto" not in supported:
        wanted = current if current in ("heat", "cool") else None
    if current == "off":
        if elapsed < min_off_minutes * 60:
            return Decision(None, None, "Minimum off time — waiting")
        if wanted not in supported:
            return Decision(None, None, "Recommended HVAC mode unsupported")
        return Decision("start", wanted, "Permission on — start AC")
    if recommended == "idle" and "auto" not in supported and current in ("heat", "cool"):
        return Decision(None, current, "Comfort stable — Auto unsupported, maintaining mode")
    if wanted is None or wanted not in supported:
        return Decision(None, current, "Recommended HVAC mode unsupported")
    if current == wanted:
        return Decision(None, current, "Permission on — maintaining mode")
    if elapsed < min_mode_minutes * 60:
        return Decision(None, current, "Minimum mode hold — maintaining mode")
    return Decision("change", wanted, "Permission on — select predictive mode")


def target_in_native_unit(target_c, unit, minimum, maximum, step):
    """Round the comfort midpoint to the climate entity's supported setpoint step."""
    try:
        target = float(target_c)
        lo, hi = float(minimum), float(maximum)
        increment = float(step or 1)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(isfinite(v) for v in (target, lo, hi, increment)) or increment <= 0 or lo > hi:
        return None
    if unit in ("°F", "F"):
        target = target * 9 / 5 + 32
    elif unit in ("K", "°K"):
        target += 273.15
    elif unit not in ("°C", "C", None):
        return None
    target = min(hi, max(lo, target))
    return round(min(hi, max(lo, lo + round((target - lo) / increment + 1e-8) * increment)), 3)
