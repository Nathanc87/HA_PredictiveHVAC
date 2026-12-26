"""Pure-Python thermal model. Temperatures are always Celsius internally."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from math import exp, isfinite
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

MIN_POINTS = 24
MIN_DAYS = 3

def numeric(value: Any, minimum: float = -70, maximum: float = 80) -> float | None:
    """Reject missing, infinite and physically implausible readings."""
    try:
        result = float(value)
        return result if isfinite(result) and minimum <= result <= maximum else None
    except (ValueError, TypeError, OverflowError):
        return None

def celsius(value: Any, unit: str | None = None) -> float | None:
    """Convert HA's reported native temperature unit to Celsius."""
    if unit in ("°F", "F"):
        reading = numeric(value, -100, 200)
        return None if reading is None else numeric((reading - 32) * 5 / 9)
    if unit in ("K", "°K"):
        reading = numeric(value, 150, 400)
        return None if reading is None else numeric(reading - 273.15)
    if unit not in (None, "°C", "C"):
        return None
    return numeric(value)

@dataclass(frozen=True)
class Sample:
    ts: float
    indoor: float | None
    outdoor: float | None
    mode: str
    action: str | None = None
    high_today: float | None = None
    low_today: float | None = None
    high_tomorrow: float | None = None
    low_tomorrow: float | None = None
    stable_since: float | None = None
    predicted_1h: float | None = None
    predicted_2h: float | None = None
    predicted_4h: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)

@dataclass(frozen=True)
class Point:
    ts: float
    hour: float
    gap: float
    rate: float
    day: str

def hour_of(dt: datetime) -> float:
    return dt.hour + dt.minute / 60

def points_from(samples: list[Sample], zone: ZoneInfo):
    """Only use consecutive, valid 10–25-minute observations in the same mode."""
    passive, heating, cooling = [], [], []
    for prev, curr in zip(samples, samples[1:]):
        elapsed = (curr.ts - prev.ts) / 3600
        if not 10 / 60 <= elapsed <= 25 / 60:
            continue
        if None in (prev.indoor, curr.indoor, prev.outdoor, curr.outdoor):
            continue
        if curr.stable_since is not None and curr.stable_since > prev.ts:
            continue
        rate = (curr.indoor - prev.indoor) / elapsed
        if abs(rate) > 4:  # likely sensor spike or relocation
            continue
        dt = datetime.fromtimestamp(prev.ts, zone)
        point = Point(prev.ts, hour_of(dt), prev.outdoor - prev.indoor, rate, dt.date().isoformat())
        if prev.mode == curr.mode == "off":
            passive.append(point)
        elif prev.action == curr.action == "heating" and prev.mode == curr.mode == "heat":
            heating.append(point)
        elif prev.action == curr.action == "cooling" and prev.mode == curr.mode == "cool":
            cooling.append(point)
    return passive, heating, cooling

def estimate(points: list[Point], gap: float, hour: float, now: float) -> tuple[float, int, int]:
    """Blend recent comparable behaviour with matching prior-year seasons.

    Recent samples remain dominant. Previous-year samples contribute only when
    close to the same annual season, preventing unrelated winter/summer data
    from overpowering recent changes to the building or equipment.
    """
    candidates = []
    for p in points:
        hour_gap = abs(p.hour - hour)
        hour_gap = min(hour_gap, 24 - hour_gap)
        gap_delta = abs(p.gap - gap)
        if hour_gap > 4 or gap_delta > 5:
            continue
        age_days = max(0, (now - p.ts) / 86400)
        similarity = exp(-gap_delta / 3 - hour_gap / 2)
        recent = 0.8 * exp(-age_days / 60)
        # Small seasonal influence around the same time of year in prior years.
        annual_distance = min(abs(age_days - 365.25), abs(age_days - 730.5))
        seasonal = 0.2 * exp(-annual_distance / 30) if age_days >= 300 else 0.0
        weight = similarity * (recent + seasonal)
        if weight < 1e-6:
            continue
        candidates.append((p, weight))
    # Do not count negligible old weights as strong training evidence.
    peak = max((w for _, w in candidates), default=0)
    significant = [p for p, w in candidates if peak and w >= peak * 0.05]
    count = len(significant)
    days = len({p.day for p in significant})
    baseline = max(-1.5, min(1.5, gap * 0.06))
    if not candidates:
        return baseline, 0, 0
    center = median(p.rate for p, _ in candidates)
    total = sum(w for _, w in candidates)
    learned = sum(max(center - 0.8, min(center + 0.8, p.rate)) * w for p, w in candidates) / total
    blend = min(1.0, count / MIN_POINTS, days / MIN_DAYS)
    return max(-2, min(2, learned * blend + baseline * (1 - blend))), count, days

def forecast_outdoor(outdoor: float, now: datetime, at: datetime, forecast: dict) -> float:
    """Approximate near-term outdoor movement from daily extrema, not hourly data."""
    # Use the hourly forecast for both prediction and the graph when available.
    hourly = forecast.get("hourly") or []
    ts = at.timestamp()
    before = next((p for p in reversed(hourly) if p[0] <= ts), None)
    after = next((p for p in hourly if p[0] >= ts), None)
    if before and after and after[0] - before[0] <= 3 * 3600:
        if before[0] == after[0]:
            return before[1]
        return before[1] + (after[1] - before[1]) * (ts - before[0]) / (after[0] - before[0])
    if before and ts - before[0] <= 3600:
        return before[1]
    if after and after[0] - ts <= 3600:
        return after[1]
    # Use local wall-clock time; daily high/low alone cannot specify hourly weather.
    tomorrow = at.date() == now.date() + timedelta(days=1)
    suffix = "tomorrow" if tomorrow else "today"
    high = forecast.get("high_" + suffix)
    low = forecast.get("low_" + suffix)
    hour = hour_of(at)
    hours = max(0, (at.timestamp() - now.timestamp()) / 3600)
    # Daytime high is a soft anchor; don't use tomorrow's low for today.
    if 7 <= hour < 17 and high is not None:
        anchor = high
        # Avoid treating a daily maximum as sustained ambient temperature.
        blend = min(0.65, hours * 0.18)
    elif (hour >= 17 or hour < 7) and low is not None:
        anchor = low
        blend = min(0.5, hours * 0.12)
    else:
        return outdoor
    return outdoor + (anchor - outdoor) * blend

def predict(samples: list[Sample], indoor: float | None, outdoor: float | None,
            now: datetime, forecast: dict, settings: dict, ac_mode: str,
            zone: ZoneInfo) -> dict:
    """Produce a 1/2/4-hour no-HVAC projection and separate direction/need."""
    low, high = settings["comfort_min"], settings["comfort_max"]
    target = (low + high) / 2
    horizon, margin = int(settings["horizon"]), settings["prediction_margin"]
    passive, heating, cooling = points_from(samples, zone)
    result = {
        "indoor": indoor, "outdoor": outdoor, "comfort_min": low, "comfort_max": high,
        "target": round(target, 2), "prediction_horizon": horizon,
        "mode": "unknown", "preferred_mode": "unknown", "reason": "Indoor temperature unavailable",
        "heat_score": None, "cool_score": None, "predicted_1h": None,
        "predicted_2h": None, "predicted_4h": None, "passive_rate": None,
        "heat_rate": None, "cool_rate": None, "learning_samples": len(samples),
        "passive_samples": len(passive), "heating_samples": len(heating),
        "cooling_samples": len(cooling), "similar_samples": 0, "confidence": "unavailable",
        "temperature_change": None, "temperature_change_minutes": None,
    }
    for key, points in (("heat_rate", heating), ("cool_rate", cooling)):
        if len(points) >= MIN_POINTS and len({p.day for p in points}) >= MIN_DAYS:
            result[key] = round(median(p.rate for p in points), 2)
    if len(samples) >= 2:
        a, b = samples[-2:]
        elapsed = (b.ts - a.ts) / 60
        if 10 <= elapsed <= 25 and None not in (a.indoor, b.indoor) and now.timestamp() - b.ts <= 25 * 60:
            result["temperature_change"] = round(b.indoor - a.indoor, 2)
            result["temperature_change_minutes"] = round(elapsed, 1)
    if indoor is None:
        return result
    predictions = []
    if outdoor is not None:
        rate, count, days = estimate(passive, outdoor - indoor, hour_of(now), now.timestamp())
        result.update(passive_rate=round(rate, 2), similar_samples=count,
                      confidence="learned" if count >= MIN_POINTS and days >= MIN_DAYS else
                      "blended" if count else "baseline")
        temp = indoor
        for step in range(1, 17):
            at = now + timedelta(minutes=15 * step)
            ambient = forecast_outdoor(outdoor, now, at, forecast)
            rate, _, _ = estimate(passive, ambient - temp, hour_of(at), now.timestamp())
            temp += rate * 0.25
            predictions.append(temp)
            if step in (4, 8, 16):
                result[f"predicted_{step // 4}h"] = round(temp, 2)
    else:
        result["confidence"] = "indoor_only"
    considered = [indoor] + predictions[:horizon * 4]
    heat_risk = max(0, low - min(considered))
    cool_risk = max(0, max(considered) - high)
    # Scores are normalized degree-of-discomfort indicators, not probabilities.
    result["heat_score"] = round(min(10, heat_risk * 4), 1)
    result["cool_score"] = round(min(10, cool_risk * 4), 1)
    # Avoid morning heating when passive warming is already expected.
    # The no-HVAC forecast is the primary evidence. A warm upcoming outdoor
    # forecast reinforces it, but cannot alone override a cooling indoor trend.
    future = predictions[:max(1, horizon * 4)]
    future_peak = max(future) if future else indoor
    warming = future_peak >= indoor + 0.3
    warming_to_comfort = future_peak >= low - margin
    near_comfort = indoor >= low - 1.5
    if indoor < low:
        if near_comfort and warming and (
            warming_to_comfort or
            (forecast.get("high_today") is not None
             and forecast["high_today"] >= high + 1.0)
        ):
            mode, reason = "idle", "Passive warming forecast — avoid heating before daytime warming"
        elif cool_risk > margin and indoor >= low - 1.0:
            mode, reason = "idle", "Forecast warming above comfort — avoid heating"
        else:
            mode, reason = "heat", "Indoor temperature below comfort minimum"
    elif indoor > high:
        mode, reason = "cool", "Indoor temperature above comfort maximum"
    elif heat_risk > margin and heat_risk >= cool_risk and cool_risk <= margin:
        mode, reason = "heat", "Projected indoor temperature below comfort range"
    elif cool_risk > margin:
        mode, reason = "cool", "Projected indoor temperature above comfort range"
    else:
        mode, reason = "idle", "Indoor temperature and available projection within comfort tolerance"
    if mode == "idle" and heat_risk > margin and cool_risk > margin:
        reason = "Forecast crosses both comfort limits — neutral automatic operation"
    # Idle means no heating/cooling demand: use combined heating/cooling mode.
    # When active correction is needed, the preferred mode must agree with
    # the actual recommendation rather than temperature midpoint heuristics.
    preferred = "heat_cool" if mode == "idle" else mode
    if outdoor is None:
        reason += "; outdoor data unavailable, indoor-only decision"
    result.update(mode=mode, preferred_mode=preferred, reason=reason)
    return result
