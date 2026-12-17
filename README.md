# Predictive HVAC

A Home Assistant custom integration that predicts whether a reverse-cycle air
conditioner should heat or cool using measured indoor/outdoor temperature,
daily weather forecasts and a locally learned model of the building.

**Climate control is disabled by default.** If enabled, a user-selected
external permission entity determines when the HVAC is allowed to run.
The integration chooses the mode, optional fan speed and optional setpoint; it does not calculate
solar availability. Learning continues even if climate control is disabled.

## Install (HACS)

1. Open HACS, then the three-dot menu → **Custom repositories**.
2. Add `https://github.com/Nathanc87/HA_PredictiveHVAC` as an **Integration**.
3. Download Predictive HVAC from the default branch and restart Home Assistant.
4. Settings → Devices & services → Add integration → **Predictive HVAC**.
5. Select the indoor temperature sensor, one or more weather forecast entities, optional outdoor temperature sensor, and HVAC climate entity.
   Select comfort minimum/maximum (defaults 23–24 °C), forecast horizon (default
   4 hours) and forecast margin (default 0.25 °C).

For a manual installation, copy the complete `custom_components/predictive_hvac`
directory into your Home Assistant `/config/custom_components/` and restart.

The integration uses Home Assistant's daily weather forecast action. Hourly
forecast support is **not** required. Missing forecast extrema remain unknown.
No additional Python packages or API keys are required. Target HA: 2025.6+;
The initial advisory integration has been checked on a running HA instance;
the v0.5.0 multi-weather and adaptive controls require live verification.

## Multiple weather sources and outdoor measurement (v0.5.0)

Under **Settings → Connected entities**, add one to ten weather entities, select
a combination strategy, and optionally select a local outdoor temperature sensor.
Move weather entities up/down to set the preferred order.

- **Average available sources** (default): average valid daily forecast extrema
  individually after converting them to Celsius. A missing low does not
  contribute zero or prevent the other sources from supplying it.
- **Priority order / fallback:** use the first provider with a valid value
  for each forecast field. When a provider fails, a fresh forecast from another
  provider is preferred over the failed provider's cache. A still-valid cached
  field is used only if no fresh value is available.
- Forecasts are requested independently every 30 minutes with a 15-second
  timeout per source; failed providers cannot block successful ones indefinitely.
  Per-source caches expire after two hours and are matched by local calendar date.
- The configured outdoor sensor is the primary **current temperature**
  measurement. When missing, invalid or unavailable, current weather temperatures
  use the same average/priority strategy. Forecasts always come from the weather
  providers, not the temperature sensor.
- The overview lists the selected weather providers, their status and today's
  high/low, and the active outdoor temperature source. The forecast status sensor
  exposes provider/field diagnostics; the outdoor source sensor identifies which
  measurements were used. All provider temperature readings are converted to °C
  before combination.

Upgrading from a single weather entity preserves the configuration and its
existing learning profile. Selecting a different provider combination or outdoor
measurement starts a separate learning profile (previous logs are retained, and
restored when returning to the original mapping). As before, changes to source
connections disarm climate control and require re-enabling it after checking
the dashboard. Power permission and predictive mode logic are unchanged.

## Optional climate control

Configure it in the Predictive HVAC sidebar under **Settings → Connected
entities / Climate control**:

1. Select your indoor temperature, weather forecast sources, optional outdoor temperature sensor and climate entity.
2. Select an external **run permission** entity: a binary sensor, input boolean
   or switch with explicit `on`/`off` states. Your existing solar-power logic
   can calculate that permission, including threshold timing and hysteresis.
3. Save; source or permission changes reload this integration and automatically
   disable control. Each indoor/weather/outdoor/climate measurement combination retains its own
   learning history.
4. Disable any other automation that directly turns this AC on/off or changes
   its HVAC mode, before enabling the integration's climate control. It must
   be the sole automatic controller of the selected climate entity.
5. Set the fan and swing modes (optional), apply comfort target (optional),
   minimum off time (default 5 minutes), and minimum mode hold (default 30
   minutes), then enable climate control.

| Master climate control | Permission | Behaviour |
|---|---|---|
| Off | Any | Observation/learning only; no climate service calls. |
| On | On | Start in the preferred heat/cool mode after the minimum off time. Maintain operation until permission turns off. Change heat/cool only after the minimum mode hold. |
| On | Off | Turn the AC off, regardless of comfort or forecast. |
| On | Unknown/unavailable | Pause commands; no new start or stop until permission returns. Existing AC state is not assumed or changed. |

Control also pauses when the climate entity is unavailable. A missing or stale
temperature/prediction prevents a start or mode change, but does not prevent an
explicit permission-off stop. The HVAC must advertise heat, cool and off modes.
Setpoints are rounded to the device's supported temperature step and clamped
to its range. Fixed fan/swing modes are applied once for each active mode/session (or when the configured selection changes).
A minimum mode hold prevents rapid reversals; permission-off always wins.
The master switch (`switch.predictive_hvac_climate_control`, default entity
ID) allows manual operation without disabling learning. Turning the master
off leaves the AC in its current state; if you want to turn it off first,
set permission off while automatic control is still enabled.

### Adaptive fan speed and AC setpoint (v0.4.0)

Both features are opt-in. Enable them in the sidebar under **Settings →
Climate control → Adaptive control**. Existing installations retain fixed
fan and target settings until the adaptive features are enabled.

The separate indoor sensor is the room-temperature reference. The fan starts
from these adjustable thresholds, measured in the heating/cooling direction
relative to the midpoint of the comfort band:

| Room error in selected direction | Fan speed |
|---|---|
| Less than 0.4 °C (including overshoot) | Quiet |
| 0.4–1.0 °C | Low |
| 1.0–2.0 °C | Medium |
| 2.0 °C or more | High |

Fan changes use 0.15 °C hysteresis. Unsupported named speeds are mapped to
the nearest advertised standard speed; otherwise auto or the configured
supported fixed speed is used, if available.

Enable both **Apply comfort target** and **Adaptive AC setpoint** to let the
controller adjust the appliance thermostat. It filters the difference
between the AC's internal temperature and the separate room sensor (10-minute
time constant). The compensated setpoint is the comfort midpoint plus that
offset, minus the room-temperature error multiplied by an adjustable gain
(default 0.75). For example, if the room is at its 25 °C target while the AC
sensor reads 28 °C, the compensated AC setpoint is 28 °C. If the AC sensor
is unavailable, proportional room-temperature feedback still works.

The adjustment is limited to ±4 °C by default, constrained to the device's
temperature range and supported step. The fan and setpoint independently
have a configurable minimum command interval (default three minutes).
Setpoint quantization also uses hysteresis to avoid bouncing between steps.
Both adaptive controls are active only while external run permission and
master control are enabled and the AC confirms a supported heat/cool mode.
They do not change the existing power logic or predictive model.

The overview and new ordinary entities expose the AC's internal temperature,
actual and desired setpoint, actual and desired fan speed, and filtered
temperature offset. These are useful for monitoring and tuning the room
response. Adaptive compensation is feedback control, not a learned compressor
model, and maintaining an exact room temperature is not guaranteed. Disable
the adaptive controls or master control if you want manual fan/setpoint control.

Two sensors intentionally have different meanings:

| Entity (default name) | States | Purpose |
|---|---|---|
| `sensor.predictive_hvac_recommended_mode` | heat, cool, idle, unknown | Is heating/cooling needed now or within the prediction horizon? |
| `sensor.predictive_hvac_solar_operating_mode` | heat, cool, unknown | Direction to select when external permission allows the AC to start, including when comfort is currently satisfied. |
| `sensor.predictive_hvac_comfort_target` | Temperature | Midpoint of the adjustable comfort band, in HA's display temperature unit. |

If you prefer your original automation to retain direct AC control, leave the
master switch off and continue using the sensors in that automation. See the
[example automation](examples/solar-automation.yaml). Do not interpret
`idle` as a power-off command in either configuration.

## Sidebar panel

**Predictive HVAC** appears automatically in the Home Assistant sidebar after
the integration is installed or updated to v0.2.0 and Home Assistant is restarted.
No YAML, Lovelace resource, or separate frontend installation is required for
the sidebar. It is shown to administrators because it includes settings and
local CSV import/export controls.

- **Overview**: current temperatures, comfort range, recommended and actual AC
  mode, daily extrema, 1/2/4-hour no-HVAC projection, learning summary, and
  measured indoor/outdoor history (24 hours, 3 days or 7 days). The history graph
  uses the integration's own retained measurements, including imported data.
  Missing values and gaps are left blank; the shaded area is the *current*
  comfort band, not a record of historical comfort settings. The prediction
  graph shows actual measurements from the last four hours, previously issued
  1/2/4-hour forecasts aligned to their target times (select the comparison
  horizon), and the current four-hour outlook. Past forecasts are accumulated
  only from v0.3.0 onward; legacy logs contain measured temperatures but no
  reconstructed forecasts. All projections assume AC off; actual readings
  may include HVAC operation.
- **Learning**: sample counts, comparable passive intervals, actual-action
  learning counts, date range, CSV import/export and status.
- **Settings**: adjust and save the full comfort band, forecast horizon and
  margin together; choose source entities, external permission, master
  control, minimum off/mode times, setpoint, fan and swing options.
- With multiple configured HVAC entries, choose the system in the sidebar
  panel's header.

The page allows optional climate control through the selected external
permission entity. If the sidebar entry does not appear
after restarting, ensure you are signed in as an administrator and refresh
the frontend.

## Lovelace dashboard (optional)

Every measurement is a real Home Assistant sensor entity. Settings are number
entities that can be adjusted in the normal Entities card or in the integration
options.

For the bundled visual card:
1. Settings → Dashboards → three dots → Resources (enable Advanced Mode in
   your profile if Resources is not visible).
2. Add URL `/predictive_hvac/predictive-hvac-card.js?v=0.1.0`, type **JavaScript module**.
3. Edit dashboard → Add card → Predictive HVAC, and select the recommendation
   sensor (normally `sensor.predictive_hvac_recommended_mode`).
   Alternatively paste:

```yaml
type: custom:predictive-hvac-card
entity: sensor.predictive_hvac_recommended_mode
```

See [full dashboard stack](examples/dashboard.yaml) for settings, history and
CSV controls; [standard Entities card](examples/entities-card.yaml) needs no
custom resource. HA may append suffixes or use a custom integration name in
entity IDs; choose the actual created entities if they differ from examples.
The custom card displays Celsius. Native temperature sensor entities are
converted by HA according to its unit settings.

## Learning and historical data

- Read current states every five minutes or when a relevant source changes (debounced).
  Refresh again after HA startup and retain a valid indoor sample approximately every
  fifteen minutes. Daily forecast refresh is attempted every 30 minutes; a
  last-good forecast is usable for at most two hours. Forecast rows are matched
  by local calendar date, not their position. Unknown lows are not replaced
  by zero or tomorrow's minimum.
- Store up to 120 days / 12,000 samples per source combination in private
  Home Assistant storage. Version 0.3.0 preserves separately learned histories
  for different indoor/weather/outdoor/climate mappings; switching back restores
  the matching history. Existing v0.2.x history migrates to the original mapping. Learning and model persistence are independent of
  solar automations.
- Learn passive temperature change from successive 10–25 minute readings when
  the AC is off. Reject temperature jumps above 4 °C/h, missing values, large
  gaps and known climate-mode transitions. Compare observations with similar
  indoor/outdoor temperature differences and time of day, weight recent data
  more heavily, and blend with a conservative baseline until enough comparable
  intervals have been collected.
- Estimate the indoor temperature in 1, 2 and 4 hours **if the AC is off**.
  Daily high/low only softly adjusts estimated outdoor movement, not a precise
  hourly forecast. A current indoor reading outside the comfort band takes
  priority over forecast-based recommendations.
- Heat/cool scores run from 0 to 10 and represent the magnitude of current or
  predicted excursion below/above the band (4 points per degree, capped at 10),
  not a percentage or probability. The margin applies to forecast-only
  recommendations, not current comfort violations.
- Model status is `baseline`, `blended`, `learned`, `indoor_only` or
  `unavailable`. Learned means at least 24 similar observations spanning three
  separate dates at the present conditions; it is not a calibrated probability.
  Projections remain approximate even with extensive data; sunlight, occupancy,
  doors and other loads may change indoor conditions.
- Observed heating/cooling rates are calculated only when both endpoints report
  an explicit matching HVAC action, with enough samples across three dates.
  If your split system has no `hvac_action`, these rates stay unknown; its
  ambiguous `heat_cool` operation is never treated as a labeled heat/cool event.
- Indoor temperature change compares the latest two valid consecutive logging
  samples, and includes their actual interval in minutes.

### Import an existing learning CSV

1. Back up the original CSV.
2. Copy it into your HA configuration directory as
   `/config/predictive_hvac_import.csv` (case sensitive).
3. Open the Predictive HVAC device and press **Import legacy CSV**.
4. Check CSV status and learning samples. The import uses the legacy column
   order below, including logs with an older shorter header. Timestamps without
   a time zone are interpreted using HA's local time zone. All temperatures in
   the file must be Celsius.

```csv
timestamp,indoor_temperature,outdoor_temperature,forecast_high_today,forecast_low_today,forecast_high_tomorrow,forecast_low_tomorrow,temperature_change,ac_state,ac_action,predictive_mode,heat_score,cool_score
2026-01-01T09:00:00,23.2,26,30,18,31,20,0,off,,idle,0,0
2026-01-01T09:15:00,23.4,26.5,30,18,31,20,0.2,off,,idle,0,0
```

The importer ignores old prediction scores and temperature-change fields,
recomputes changes from timestamps, discards malformed rows, treats legacy
forecast 0/-1 sentinels as missing, deduplicates exact timestamps, and retains
only the configured rolling history. Imported data stays on the HA host.
Use **Export learning CSV** to write an integration-specific CSV file under
`/config/`; CSV status reports the exact filename. The integration's local
storage is distinct from any previous notify-based logging automation. Keep
the old YAML logging in place until you have confirmed import and new sampling.

## Releases

Version 0.5.0 adds configurable multi-provider daily weather forecasts with
average or priority fallback, an optional outdoor temperature sensor, independent
forecast caches and source diagnostics. Legacy single-source settings and history
are preserved upon upgrade.

Version 0.4.0 adds optional adaptive fan speed, bounded temperature-offset
compensation and proportional setpoint adjustments, with diagnostics and sidebar
settings. Existing power permission, mode selection and learning are unchanged.

Version 0.3.0 adds permission-gated climate control (off by default), editable
source mapping, separated learning profiles, a master switch and actual-versus-
predicted indoor temperature history. It does not change the prediction model.

Version 0.2.1 refreshes on selected source changes and after HA startup, so a
late-restoring temperature sensor does not leave the recommendation unknown.

Version 0.2.0 adds an automatically registered sidebar panel, local history graph,
atomic settings editor and learning controls.

Version 0.1.0 was the initial test release: configuration, daily weather, passive
learning, local history, dashboard, and mode recommendation. It did not retain issued forecasts for later comparison or learn explicit
compressor performance when action data is missing. The solar thresholds and manual/auto
permission remain external by design. Use observe-only first; check the
recommendations before changing your existing automation.

Development tests: `python -m unittest discover -s tests -v` and
`node --test tests/test_panel.js`. JavaScript syntax: use `node --check` on both files in the integration’s `www` directory.
