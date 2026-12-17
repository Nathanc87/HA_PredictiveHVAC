"""Local CSV migration, export and bounded sample retention."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .const import HISTORY_DAYS, MAX_SAMPLES
from .model import Sample, numeric

FIELDS = ["timestamp_utc", "indoor_temperature_c", "outdoor_temperature_c",
          "forecast_high_today_c", "forecast_low_today_c", "forecast_high_tomorrow_c",
          "forecast_low_tomorrow_c", "ac_mode", "ac_action", "stable_since_utc",
          "predicted_indoor_1h_c", "predicted_indoor_2h_c", "predicted_indoor_4h_c"]

def merge_samples(existing: list[Sample], incoming: list[Sample], now: float) -> list[Sample]:
    # Existing entries win exact timestamp duplicates. Drop future and expired rows.
    by_ts = {s.ts: s for s in incoming}
    by_ts.update({s.ts: s for s in existing})
    cutoff = now - HISTORY_DAYS * 86400
    return sorted((s for s in by_ts.values() if cutoff <= s.ts <= now + 60),
                  key=lambda s: s.ts)[-MAX_SAMPLES:]

def import_csv(path: Path, zone: ZoneInfo) -> tuple[list[Sample], int]:
    """Read the legacy 13-column log (including its original 11-column header).

    The logger's old forecast sentinel (-1) is ignored. Neither stored predictions
    nor old temperature_change values are used for training. CSV must be Celsius.
    """
    samples, rejected = [], 0
    if path.stat().st_size > 30 * 1024 * 1024:
        raise ValueError("CSV exceeds 30 MB")
    with path.open(encoding="utf-8-sig", newline="") as file:
        first = next(csv.reader(file), [])
        file.seek(0)
        if first and first[0] == "timestamp_utc":
            for row in csv.DictReader(file):
                try:
                    stamp = datetime.fromisoformat(row["timestamp_utc"].replace("Z", "+00:00"))
                    if stamp.tzinfo is None:
                        raise ValueError("Timestamp must have timezone")
                    indoor = numeric(row["indoor_temperature_c"], 0, 60)
                    if indoor is None:
                        raise ValueError("Missing indoor temperature")
                    stable_raw = row.get("stable_since_utc")
                    stable = (datetime.fromisoformat(stable_raw.replace("Z", "+00:00")).timestamp()
                              if stable_raw else None)
                    samples.append(Sample(
                        stamp.timestamp(), indoor, numeric(row.get("outdoor_temperature_c")),
                        row.get("ac_mode") or "off", row.get("ac_action") or None,
                        numeric(row.get("forecast_high_today_c")),
                        numeric(row.get("forecast_low_today_c")),
                        numeric(row.get("forecast_high_tomorrow_c")),
                        numeric(row.get("forecast_low_tomorrow_c")), stable,
                        numeric(row.get("predicted_indoor_1h_c")),
                        numeric(row.get("predicted_indoor_2h_c")),
                        numeric(row.get("predicted_indoor_4h_c")),
                    ))
                except (ValueError, TypeError, KeyError, OverflowError, AttributeError):
                    rejected += 1
            return samples, rejected
        for row in csv.reader(file):
            if not row or row[0].strip().lower() in ("timestamp", "datetime", "time", "date"):
                continue
            try:
                if len(row) not in (11, 13, 14, 17):
                    raise ValueError("Malformed row")
                stamp = datetime.fromisoformat(row[0].strip().replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=zone)
                indoor = numeric(row[1], 0, 60)
                outdoor = numeric(row[2])
                mode = row[8].strip().lower()
                if mode not in ("off", "heat", "cool", "heat_cool", "auto", "dry", "fan_only"):
                    raise ValueError("Unknown mode")
                if indoor is None:
                    raise ValueError("Missing indoor temperature")
                action = row[9].strip().lower()
                def forecast(i):
                    value = numeric(row[i])
                    # Zero was also used by early logger versions for missing lows.
                    return None if len(row) < 14 and value in (-1, 0) else value
                stable = numeric(row[13], 0, 4e9) if len(row) >= 14 else None
                samples.append(Sample(stamp.timestamp(), indoor, outdoor, mode,
                                      action if action in ("heating", "cooling", "idle", "off") else None,
                                      forecast(3), forecast(4), forecast(5), forecast(6), stable,
                                      *(numeric(row[i]) if len(row) == 17 else None for i in (14, 15, 16))))
            except (ValueError, IndexError, OverflowError, OSError):
                rejected += 1
    return samples, rejected

def export_csv(path: Path, samples: list[Sample]) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(FIELDS)
        for s in samples:
            writer.writerow([datetime.fromtimestamp(s.ts, timezone.utc).isoformat(), s.indoor,
                             s.outdoor, s.high_today, s.low_today, s.high_tomorrow, s.low_tomorrow,
                             s.mode, s.action,
                             datetime.fromtimestamp(s.stable_since, timezone.utc).isoformat()
                             if s.stable_since is not None else None,
                             s.predicted_1h, s.predicted_2h, s.predicted_4h])
    tmp.replace(path)
