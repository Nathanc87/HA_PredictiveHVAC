"""Parse daily forecasts by local calendar date rather than list index."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .model import celsius

KEYS = ("high_today", "low_today", "high_tomorrow", "low_tomorrow")

def daily_forecast(items: list, now: datetime, zone: ZoneInfo, unit: str | None) -> dict:
    result = dict.fromkeys(KEYS)
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            dt = datetime.fromisoformat(str(item.get("datetime")).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        day = dt.astimezone(zone).date() if dt.tzinfo else dt.date()
        if day == now.date():
            suffix = "today"
        elif day == now.date() + timedelta(days=1):
            suffix = "tomorrow"
        else:
            continue
        result[f"high_{suffix}"] = celsius(item.get("temperature"), unit)
        result[f"low_{suffix}"] = celsius(item.get("templow"), unit)
    return result


def combine_forecasts(sources, strategy):
    """Combine each daily extremum independently; fresh beats failed-source cache.

    sources is an ordered list of dicts containing entity_id, values, status,
    and age_minutes. Missing or expired fields are never converted to zero.
    """
    result = dict.fromkeys(KEYS)
    contributors = {}
    used = {}
    for key in KEYS:
        available = [s for s in sources if s["status"] in ("daily", "cached")
                     and s["values"].get(key) is not None]
        fresh = [s for s in available if s["status"] == "daily"]
        chosen = fresh or available
        if strategy == "priority":
            chosen = chosen[:1]
        contributors[key] = [s["entity_id"] for s in chosen]
        if chosen:
            result[key] = round(sum(s["values"][key] for s in chosen) / len(chosen), 2)
            used.update({s["entity_id"]: s for s in chosen})
    if not used:
        return result, "unavailable", None, contributors
    cache_used = any(s["status"] == "cached" for s in used.values())
    age = max((s["age_minutes"] for s in used.values() if s["age_minutes"] is not None), default=None)
    return result, "cached" if cache_used else "daily", age, contributors


def outdoor_temperature(states, sensor_id, weather_ids, strategy, default_unit):
    """Prefer a valid dedicated measurement; use weather readings as fallback."""
    sensor = states.get(sensor_id) if sensor_id else None
    if sensor and sensor.state not in ("unknown", "unavailable"):
        value = celsius(sensor.state, sensor.attributes.get("unit_of_measurement"))
        if value is not None:
            return value, [sensor_id]
    available = []
    for entity_id in weather_ids:
        state = states.get(entity_id)
        if state and state.state not in ("unknown", "unavailable"):
            value = celsius(state.attributes.get("temperature"),
                            state.attributes.get("temperature_unit") or default_unit)
            if value is not None:
                available.append((entity_id, value))
    if strategy == "priority":
        available = available[:1]
    if not available:
        return None, []
    return round(sum(v for _, v in available) / len(available), 2), [e for e, _ in available]

def hourly_forecast(items, now, unit):
    """Validate and normalize hourly temperatures."""
    points = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            at = datetime.fromisoformat(str(item.get("datetime")).replace("Z", "+00:00"))
            if at.tzinfo is None:
                continue
            value = celsius(item.get("temperature"), unit)
            ts = at.timestamp()
            if value is not None and now.timestamp() - 3600 <= ts <= now.timestamp() + 30 * 3600:
                points[ts] = round(value, 2)
        except (ValueError, TypeError, OverflowError):
            continue
    return [[ts, points[ts]] for ts in sorted(points)]


def combine_hourly(sources, strategy, now):
    """Combine hourly providers, with interpolation and priority fallback."""
    result = []
    for hour in range(1, 25):
        ts = now.timestamp() + hour * 3600
        candidates = []
        for source in sources:
            if source.get("hourly_status") not in ("hourly", "cached"):
                continue
            points = source.get("hourly", [])
            before = next((p for p in reversed(points) if p[0] <= ts), None)
            after = next((p for p in points if p[0] >= ts), None)
            if before and after and after[0] - before[0] <= 3 * 3600:
                value = before[1] if before[0] == after[0] else before[1] + (after[1] - before[1]) * (ts - before[0]) / (after[0] - before[0])
            elif before and ts - before[0] <= 3600:
                value = before[1]
            elif after and after[0] - ts <= 3600:
                value = after[1]
            else:
                continue
            candidates.append((source["hourly_status"], value))
        fresh = [v for status, v in candidates if status == "hourly"]
        values = fresh or [v for _, v in candidates]
        if values:
            result.append([ts, round(values[0] if strategy == "priority" else sum(values) / len(values), 2)])
    return result
