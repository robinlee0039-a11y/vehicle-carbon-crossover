# Scenario and report field reference

[English](fields.en.md) · [简体中文](fields.md)

JSON uses UTF-8 (a BOM is accepted). Exported CSV uses UTF-8 with BOM. Numbers must be finite; booleans, negative consumption, NaN, and Infinity are rejected. Additional metadata is retained in `summary.json.input`.

Version 0.3 optionally accepts a complete `lifecycle` inventory on both vehicles; see the [lifecycle field and timing guide](lifecycle.en.md). Legacy inputs without inventories keep their original manufacturing-plus-use behavior.

## Common root fields

| Field | Type / unit | Meaning |
| --- | --- | --- |
| `schema_version` | integer | Must be 1, including US inputs |
| `scenario_id` | nonempty string | Required cross-project scenario identifier |
| `input_units` | `metric` or `us` | Optional; defaults to metric; chooses input schema, not display units |
| `currency` | nonempty string | Defaults to CNY; US examples explicitly use USD; no exchange conversion |
| `currency_year` | integer 1900..2200 | Optional shared currency year, passed to fleet export |
| `vehicle_count` | positive integer | Defaults to 1; applied once during fleet export |
| `evaluation_years` | positive number / years | Defaults to 1; not inferred from mileage |
| `baseline`, `improved` | vehicle objects | Required |
| `stages` | nonempty list | Ordered stages on a common mileage timeline |
| `provenance`, `data_status`, `boundary_note` | metadata | Recommended source, assumptions, boundary, and synthetic/observed status |

## Vehicle fields

| Field | Meaning |
| --- | --- |
| `name` | Required nonempty name |
| `powertrain` | Optional ICE, BEV, HEV, PHEV, FCEV, or other; does not replace energy inputs |
| `manufacturing_kg` | Required nonnegative kg CO2e/vehicle, entered at mileage zero |
| `energy_per_100km` | Required for metric inputs: `{energy_id: nonnegative amount}` |
| `energy_per_100mi` | Required instead for US inputs: `{energy_id: nonnegative amount}` |
| `energy_units` | Required units for all default or stage-only energy IDs |

Metric units may be declared explicitly, for example gasoline `L` and electricity `kWh`. Native US input units are `USgal`, `kWh`, `kg`, or `MJ`. Liquid gallons must explicitly use `USgal`; ambiguous or imperial gallon labels are rejected. Both vehicles must declare the same unit for a shared energy ID.

US consumption converts as `amount_per_100mi / 1.609344`, additionally multiplying US gallons by 3.785411784 to produce liters. Electricity remains kWh. Do not specify both per-100-mile and per-100-km fields in one native-US vehicle object. MPG must first become `100/mpg` USgal/100mi; MPGe is not a physical fuel input.

## Stage and factor fields

| Field | Meaning |
| --- | --- |
| `name` | Optional stage label |
| `distance_km` | Required positive distance for metric input |
| `distance_mi` | Required instead for US input |
| `factors` | Shared `{energy_id: factor_object}` table |
| `baseline_factors`, `improved_factors` | Optional per-vehicle factor overrides, falling back to shared factors |
| `baseline_energy_per_100km`, `improved_energy_per_100km` | Optional full-stage consumption replacements for metric input |
| `baseline_energy_per_100mi`, `improved_energy_per_100mi` | Corresponding replacements for US input |

Every factor used by nonzero consumption must contain:

| Factor field | Rule |
| --- | --- |
| `value` | Nonnegative numeric factor |
| `unit` | `kg CO2e/` plus the matching energy unit; CO₂e spelling is also accepted |
| `source` | Nonempty source/assumption string; include URL and table item when available |
| `year` | Integer 1900..2200 |
| `region` | Nonempty geographic scope |
| `boundary` | Nonempty scope, identical across every used factor |

For a US gallon factor the exact unit is `kg CO2e/USgal`; its value is divided by 3.785411784 when normalized to kg CO2e/L. Numerators and scope are never changed: a tailpipe **CO2** factor cannot be labelled **CO2e** to satisfy the schema. All US examples instead use clearly synthetic well-to-wheel CO2e assumptions for both fuel and electricity. Zero consumption does not require a factor.

The normalizer stores the original US scenario as `input.original_input`, changes canonical `input_units` to metric, and records conversion definitions under `input.unit_conversion`. A normalized file is safe to analyze again without a second conversion. CLI overrides change the active canonical input; the retained original input remains the pre-override source snapshot.

## Outputs and presentation

`summary.json` always uses the following canonical units, independent of `--lang` and `--units`:

| Key | Meaning |
| --- | --- |
| `horizon_km` | Analyzed horizon, km |
| `equality_points_km` | Sorted isolated equality points, km |
| `equality_intervals_km` | Merged closed `start_km` / `end_km` intervals |
| `sustained_breakeven_km` | Earliest point never worse again through the horizon; null if unavailable |
| `baseline_total_kg`, `improved_total_kg` | End-of-horizon kg CO2e/vehicle |
| `net_abatement_kg` | Baseline minus improved, kg CO2e/vehicle; may be negative |
| `language` | `en` or `zh`; defaults to zh |
| `status` | Human equality status in the selected language |
| `display` | Human distances with explicit `distance_unit=mi` or `km` |
| `segments`, `points` | Canonical segment calculations and cumulative boundary values |
| `input` | Complete active input and provenance |

`display` contains `horizon_distance`, `equality_points`, intervals with `start` / `end`, and `sustained_breakeven_distance`. It is additive presentation data; downstream code should keep using canonical fields. `segments.csv` remains km, kg CO2e, and kg CO2e/km. SVG titles, labels, and mileage ticks follow the requested language and display units.

`--horizon-mi` and `--horizon-km` only truncate, never extrapolate. Neither automatically changes evaluation years; pass `--evaluation-years` explicitly when truncation also changes the time period. Emissions tolerance is 1e-8 kg CO2e.

## Fleet CSV

Required columns: `id,group,name,upfront_cost,net_cost,abatement_t`. Tracking columns: `scenario_id,vehicle_count,evaluation_years,currency`; `currency_year` is added when provided.

- `abatement_t = net_abatement_kg / 1000 × vehicle_count`: always metric t CO2e, even in a US display. No short-ton conversion is applied. One US short ton is 0.90718474 metric tonnes.
- For optimizer interoperability, fleet CSV `abatement_t`, `upfront_cost`, `net_cost`, `evaluation_years`, and optional `lifetime_km` are rounded to at most **8 decimal places**, using `Decimal(str(value))` and round-half-even. The emission export resolution is 1e-8 metric t CO2e (maximum rounding difference 5e-9 t); cost resolution is 1e-8 of the declared currency. The calculation API and summary JSON retain higher precision. Whole-number values remain whole numbers in CSV.
- Both costs are whole-measure amounts in the declared currency. `net_cost` already includes upfront cost and can be negative. No automatic exchange rate, inflation adjustment, or discounting is applied.
- Costs and quantities must represent the same evaluation period. Measures in the same `group` are mutually exclusive; cross-group effects must be additive before import into the optimizer.
- Keep the summary JSON alongside the CSV for complete factor and manufacturing provenance.

Successful CLI runs return 0. Invalid inputs or file errors return 2 with contextual stderr output. Reports are written only after input, computation, and requested fleet-export validation pass. Input URLs and commands are not executed.
