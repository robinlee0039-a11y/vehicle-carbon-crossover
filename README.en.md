# Vehicle Carbon Crossover

[English](README.en.md) · [简体中文](README.md)

Find when a vehicle improvement repays its additional manufacturing emissions. Compare gasoline **ICE**, battery electric **BEV**, non-plug-in hybrid **HEV**, and plug-in hybrid **PHEV** vehicles over the same mileage, including changing energy factors and mixed-energy operation.

Python 3.11+, no runtime dependencies, fully offline examples, MIT licensed. Version 0.2.0 adds English reports and native US inputs while keeping canonical exchange fields in SI units.

![Synthetic US gasoline versus BEV comparison](examples/us/expected-bev/crossover.svg)

## Run the US example

From the repository directory:

```sh
python -m vehicle_carbon_crossover examples/us/ice-vs-bev.json --lang en --units us --out results/us-bev
python -m vehicle_carbon_crossover examples/us/ice-vs-hev.json --lang en --units us --out results/us-hev
python -m vehicle_carbon_crossover examples/us/ice-vs-phev.json --lang en --units us --out results/us-phev
python -m unittest discover -s tests -v
```

No installation or network access is required for these commands. To install the console command:

```sh
python -m venv .venv
# macOS / Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install .
vehicle-carbon-crossover --lang en --help
```

Installing build tools may need network access. CLI stdout and stderr use UTF-8, including redirected output in Windows shells. The default report/help language remains Chinese; choose `--lang en` for English. `--units us` changes chart labels and the human `display` object to miles, independently of the input unit system.

## US inputs and assumptions

The US examples use **2024 USD**, 10 applicable vehicles, and a five-year, 100,000-mile observation period. All vehicle consumption, manufacturing emissions, and energy emission factors are **synthetic assumptions**, not observed US vehicle ratings or official CO2e factors.

| Vehicle | Consumption per 100 miles | Manufacturing kg CO2e/vehicle | Total at 100,000 miles, kg CO2e/vehicle | Net reduction versus ICE, kg CO2e/vehicle |
| --- | --- | ---: | ---: | ---: |
| Gasoline ICE baseline | 3.333333 USgal, equivalent to 30 mpg | 6,000 | 42,666.67 | 0 |
| BEV | 30 kWh | 10,000 | 20,500.00 | 22,166.67 |
| HEV | 2.222222 USgal, equivalent to 45 mpg | 7,000 | 31,444.44 | 11,222.22 |
| PHEV | 1.25 USgal + 16 kWh | 8,500 | 27,850.00 | 14,816.67 |

The examples assume 11 kg CO2e/USgal and electricity factors of 0.4 then 0.3 kg CO2e/kWh over two equal 50,000-mile stages. Both energy factors share an explicitly **synthetic well-to-wheel boundary**. They are not EPA tailpipe CO2 values relabelled as CO2e. Manufacturing assumptions are separately stated. PHEV fuel and electricity together describe one weighted duty cycle; do not add two full-mileage profiles.

Use your own US location, year, grid mix, charging profile, energy consumption, and consistent-boundary factors before drawing conclusions about real vehicles. Dollar values are passed through without currency conversion, inflation adjustment, discounting, taxes, or incentives being inferred.

Native US JSON uses `input_units: "us"`, `energy_per_100mi`, `distance_mi`, and the explicit volume unit `USgal`. A factor for that fuel must use `kg CO2e/USgal`. Manufacturing emissions remain kg CO2e/vehicle. The adapter converts to canonical km and liters before applying the existing model, preserving the original US input and conversion constants in the report. See [the complete field reference](docs/fields.en.md).

Exact conversion definitions:

- 1 mile = 1.609344 km.
- 1 US liquid gallon = 3.785411784 L. Imperial gallons are not accepted as `USgal`.
- `t CO2e` always means **metric tonnes**, 1,000 kg, including US fleet exports. It does not mean US short tons; 1 short ton = 0.90718474 metric tonnes.

MPG is not a JSON field: convert a positive mpg rating using `USgal/100mi = 100 / mpg`. The adapter does not treat MPGe as physical gallons or infer electric consumption from it.

## Adjust the scenario

```sh
# Native US input: improved energy is kWh/100mi, factor is kg CO2e/USgal.
python -m vehicle_carbon_crossover examples/us/ice-vs-bev.json --lang en --units us --improved-energy electricity=28 --factor 0:gasoline=11.2 --out results/us-adjusted

# Shorten the horizon to 20,000 miles; no post-horizon extrapolation.
python -m vehicle_carbon_crossover examples/us/ice-vs-bev.json --lang en --units us --horizon-mi 20000 --out results/us-short

# Existing metric scenarios can also be displayed in English and miles.
python -m vehicle_carbon_crossover examples/lightweight.json --lang en --units us --out results/metric-in-miles
```

`--improved-energy` and `--factor` use the current input's declared unit system: per 100 miles / US gallons for `input_units="us"`, otherwise per 100 km / the declared energy units. `--horizon-mi` and `--horizon-km` are mutually exclusive. `--savings-percent` changes consumption relative to the baseline. Edit stage-specific consumption directly in JSON; ambiguous global overrides are rejected.

## Results and method

Every run writes `summary.json`, `segments.csv`, and `crossover.svg`. The JSON includes all isolated equality points, all equality intervals, the earliest sustained break-even point through the observation horizon, end-of-period emissions, units, and input provenance. The CSV is UTF-8 with BOM for spreadsheet compatibility.

```text
Stage use emissions = stage distance / 100 × Σ(consumption × factor)
Cumulative emissions = manufacturing + cumulative use emissions
Net abatement = baseline cumulative emissions − improved cumulative emissions
```

Intersections are solved analytically within each linear stage. A sustained break-even means the improved vehicle is never worse again through the provided horizon, including equality. It is `null` if the improved vehicle is worse at the end, zero if it is already better and stays better, or the horizon itself if equality is reached only at the end. No result predicts behavior beyond the supplied stages.

`status` describes whether equality occurred, independently of sustained superiority. An improved vehicle that is always better has `No equality within horizon` and `sustained_breakeven_km=0`. An absolute comparison tolerance of 1e-8 kg CO2e is used.

Canonical JSON keys such as `horizon_km`, `equality_points_km`, and `sustained_breakeven_km` remain kilometers in every language and display mode. The additive `display` object contains distances labelled `mi` or `km`. Segment CSV fields also remain canonical SI. This prevents an English display option from silently changing downstream calculations.

The original acceptance scenario remains unchanged: the baseline is 6,000 kg and 6.5 L/100 km; the improved vehicle is 6,600 kg and 5.5 L/100 km; the factor is 2.5 kg CO2e/L. Break-even occurs at 24,000 km and net abatement at 60,000 km is 900 kg/vehicle.

## Export a US fleet investment

```sh
python -m vehicle_carbon_crossover examples/us/ice-vs-bev.json --lang en --units us --out results/us-bev --fleet-csv results/us-bev/fleet_measure.csv --upfront-cost 10000 --net-cost -5000 --group us-sedan-update
```

For ten vehicles, the example exports approximately 221.666667 **metric t CO2e**, with `currency=USD`, `currency_year=2024`, `evaluation_years=5`, and the originating scenario ID. Both costs are whole-fleet incremental amounts: net cost includes upfront cost; a negative net cost means lifecycle savings. The optimizer does not multiply by the vehicle count again. Keep the accompanying summary JSON to trace the factors and manufacturing assumptions.

The CSV imports into [abatement-budget](https://github.com/robinlee0039-a11y/abatement-budget). [china-vehicle-benchmark](https://github.com/robinlee0039-a11y/china-vehicle-benchmark) exports canonical metric scenarios that this calculator can read and display in miles. Merge measures only after aligning currency, currency year, evaluation period, boundary, and additive effects. Negative-abatement scenarios remain analyzable but cannot be exported as positive abatement investments.

## Verification and coverage

31 tests cover the original acceptance cases, multiple crossings and intervals, factor and unit errors, stage-only energy, mixed-energy PHEVs, fleet conversion, Windows redirected UTF-8, exact US conversions and round trips, independently calculated US answers, English help/reports, and native-US CLI overrides. CI runs on Linux and Windows with Python 3.11, 3.12, and 3.13.

There are four synthetic metric comparisons and three synthetic US comparisons. This repository does not contain a real-vehicle dataset. Code and bundled synthetic examples are MIT licensed. Issues and pull requests should include a reproducible input, expected result, and factor boundary/source.
