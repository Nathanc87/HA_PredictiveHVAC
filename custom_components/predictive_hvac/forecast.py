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
