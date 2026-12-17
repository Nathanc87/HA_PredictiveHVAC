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
