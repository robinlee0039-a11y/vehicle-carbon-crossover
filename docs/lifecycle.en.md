# Parameterized cradle-to-grave inventory

[English](lifecycle.en.md) · [简体中文](lifecycle.md)

Version 0.3.0 adds an optional `lifecycle` inventory to **both** vehicle objects. Existing v0.2 manufacturing-plus-use inputs continue unchanged. A lifecycle result includes vehicle materials and assembly, initial battery production, distribution, energy, maintenance, explicit component replacement events, and disposal/recycling at the declared end of life.

This is a transparent calculation over user-supplied inventories under declared exclusions. A complete inventory means complete **under that declared scope**, not an ISO-verified study or an output from GREET. All bundled lifecycle values, including US and China examples, are original **synthetic scenario assumptions**. No official numerical lifecycle inventory is claimed.

## Quick examples

```sh
python -m vehicle_carbon_crossover examples/lifecycle/hand-calculation.json --lang en --out results/lifecycle-hand
python -m vehicle_carbon_crossover examples/lifecycle/cn-ice-vs-bev.json --lang en --out results/lifecycle-cn
python -m vehicle_carbon_crossover examples/lifecycle/us-ice-vs-phev.json --lang en --units us --out results/lifecycle-us
```

`cn-ice-vs-bev.json`, `cn-ice-vs-hev.json`, `cn-ice-vs-phev.json` and corresponding `us-...` inputs cover ICE, BEV, HEV, and PHEV comparisons. They assume 200,000 km and 15 years, editable parameters rather than lifetime forecasts. China examples use CNY/2025; US examples use USD/2024 and native US consumption/mileage fields. Their physical inventories are deliberately identical to demonstrate unit invariance, not country averages. The smaller 10,000 km/five-year hand example is an arithmetic test, not a recommended vehicle lifetime.

## Required sourced quantities

Every inventory quantity is an object:

```json
{"value": 100, "source": "Explicit scenario assumption", "kind": "synthetic", "year": 2024, "region": "US"}
```

`value` is finite and nonnegative; `kind` is `synthetic`, `user`, or `public`; source and region are nonempty and year is an integer 1900..2200. **Missing/null is not zero.** A zero requires an explicit value and source too. Missing inventory fields stop the computation with their exact path. Optional event costs do not determine carbon completeness; this calculator does not infer financial TCO.

Each vehicle's `lifecycle` object contains:

| Field | Unit / rule |
| --- | --- |
| `schema_version` | Integer 1 |
| `boundary_id` | Nonempty common accounting-boundary identifier |
| `lifetime_km`, `lifetime_years` | Positive declared lifetime; equal for both compared vehicles |
| `energy_factor_scope` | `well_to_wheel` or `split`, shared by both vehicles |
| `production.materials_kg` | Sourced kg CO2e/vehicle from extraction/processing of vehicle materials |
| `production.assembly_kg` | Sourced kg CO2e/vehicle for fabrication/assembly, excluding the separate initial battery |
| `production.battery_kg` | Sourced kg CO2e/vehicle for the initial battery; explicit sourced zero allowed |
| `distribution_kg` | Sourced kg CO2e/vehicle, incurred at distance zero |
| `maintenance_kg_per_km` | Sourced kg CO2e/vehicle-km, proportional to actual mileage |
| `replacement_events` | Explicit list, including `[]` when none |
| `end_of_life.processing_kg` | Sourced kg CO2e/vehicle incurred only at lifetime endpoint |
| `end_of_life.recycling_credit_kg` | Sourced nonnegative credit magnitude, subtracted once at lifetime endpoint |
| `end_of_life.allocation_method` | `cutoff` or `avoided_burden`, shared by both vehicles |
| `excluded_processes` | Explicit list, including `[]` if none; normalized sets must match across vehicles |
| `maintenance_cost_includes_replacements` | Explicit boolean, retained for financial interpretation |

Production parts must sum to the existing `manufacturing_kg` scalar within numeric tolerance. The scalar and the three parts represent the **same production burden**, not four additive burdens. Production is counted once. `cutoff` requires zero recycling credit; `avoided_burden` subtracts only the explicitly supplied credit. Carbon credits and monetary residual value are different inputs.

Full input stage distances must sum to lifetime km. `evaluation_years` must match lifetime years; if omitted it is derived from the inventory. Both vehicles must share boundary ID, normalized exclusions, allocation method, and energy-factor scope. Exclusion comparison trims surrounding whitespace and ignores letter case and ordering; original source text remains visible.

### Replacement events

```json
{
  "id": "traction-battery-1",
  "distance_km": 120000,
  "category": "battery_replacement",
  "emissions_kg": {"value": 3000, "source": "Synthetic component assumption", "kind": "synthetic", "year": 2024, "region": "US"},
  "cost": 5000
}
```

IDs must be unique within each vehicle. Distances must be greater than zero and not beyond the declared lifetime; explicit events at the endpoint are applied before endpoint cumulative values. Event emissions include production and disposal of the replaced component. Do not include that same disposed component again in final disposal. Lifespan changes never silently move replacement distances; edit or explicitly remove events outside a new lifetime before analysis.

Event `cost` is optional and, if present, nonnegative; it remains provenance only here. `--upfront-cost` and `--net-cost` are explicit whole-measure amounts, not an automatic sum of event costs. Their inventory interpretation must include all relevant financial components once before export to the optimizer. Missing event costs must not be assumed to be zero in any downstream lifecycle TCO calculation.

### Energy upstream accounting

- `well_to_wheel`: `factor.value` already bundles energy upstream and operation. It is used once; any `upstream_value`, including zero, is rejected as an overlap. Energy operation/upstream breakdowns are `null` because the bundled split is unknown.
- `split`: `factor.value` is operation only. Every nonzero energy requires nonnegative `upstream_value` in the **same denominator unit**, plus nonempty `upstream_source`. Total use emissions employ their sum; the report also shows operation and upstream separately.

Existing factor source, year, region, unit and boundary remain required, and full effective factor objects remain in `lifecycle_sources`. A supplied factor kind/data status is retained; an absent classification is explicitly unspecified rather than being treated as public data. Native US normalization converts **both** `value` and `upstream_value` from kg CO2e/USgal to kg CO2e/L. Lifecycle `lifetime_km` and event `distance_km` remain canonical km even when consumption is native US or display is in miles; conflicting mile fields are rejected.

## Event timing, crossings, and partial observations

The cumulative curve is **right-continuous**: events at a distance are applied before the reported cumulative value at that distance. The timeline preserves before/after values and the SVG draws vertical steps. Replacement and disposal jumps are not smeared over neighboring mileage.

- `equality_points_km` contains actual equal cumulative values only, not an invented equality between the two sides of a jump.
- Lifecycle `equality_intervals_km` includes `start_inclusive` and `end_inclusive`. An interval ending just before a jump can have an **open endpoint**.
- `jump_crossovers` reports jumps that change the sign of net abatement without an exact equality. The jump's mileage may still start a sustained benefit.
- `sustained_breakeven_km` is the earliest mileage from which right-continuous improved emissions never exceed the baseline again through the horizon. A temporary benefit before a later battery event is not sustained.

`--horizon-km` / `--horizon-mi` can shorten observation, but **disposal and credit occur only at the declared lifetime**, never at the shortened cutoff. The result is labelled `observation_period`, preserves declared lifetime metadata, and cannot be exported as a complete cradle-to-grave investment. Carbon is not financially discounted.

## Breakdown and source audit

`lifecycle_breakdown_kg.baseline` and `.improved` contain `materials`, `assembly`, `initial_battery`, `distribution`, `energy_total`, `energy_operation`, `energy_upstream`, `maintenance`, `replacements`, `end_of_life_processing`, `recycling_credit`, and `total`.

The recycling credit appears with a **negative sign**. `energy_total` is the amount included in total; operation and upstream are component detail and must not be added again. Complete original sourced inventory remains in `input`; effective stage factors are in `lifecycle_sources`. `lifecycle_metadata` reports declared boundary, allocation, scope, exclusions, lifetime, full/observation coverage and whether end-of-life events were applied. Both before/after event values are in `timeline`, and the SVG displays all exclusions.

In the hand example, the baseline is `1600 production + 50 distribution + 1500 energy + 100 maintenance + 100 replacement + 100 processing − 20 credit = 3430 kg`. The improved vehicle is `1800 + 70 + 800 + 80 + 500 + 120 − 200 = 3170 kg`. Net reduction is **260 kg/vehicle**. Actual equality occurs at **3055.5556 and 8611.1111 km**. At 5000 km the battery event changes net abatement from +240 to −260 kg; it is a jump crossing, not an equality. Sustained benefit begins at 8611.1111 km.

## Lifecycle fleet export

```sh
python -m vehicle_carbon_crossover examples/lifecycle/us-ice-vs-bev.json --lang en --units us --out results/lifecycle-us --fleet-csv results/lifecycle-us/fleet.csv --upfront-cost 10000 --net-cost -5000 --group us-lifecycle-sedan-update
```

Full lifecycle CSV adds `emissions_basis=cradle_to_grave`, `lifecycle_boundary_id`, `lifecycle_allocation_method`, `lifecycle_energy_factor_scope`, `lifecycle_coverage=complete`, and `lifetime_km`, alongside existing scenario, currency/year, vehicle count, and evaluation period. Abatement is whole-fleet **metric tonnes**, not US short tons. Truncated/incomplete lifecycle exports are rejected. Legacy operational CSVs retain their existing schema.

For optimizer interoperability, CSV costs, `abatement_t`, `evaluation_years`, and `lifetime_km` round half-even to at most eight decimals; JSON/API values retain precision. The abatement export resolution is 1e-8 metric t, at most 5e-9 t rounding difference. Do not mix lifecycle savings with operational-only savings, different scopes/allocation/coverage, currencies or evaluation periods in one budget query.

## Methodological context

DOE's [AFDC emissions overview](https://afdc.energy.gov/vehicles/electric-emissions) distinguishes fuel-cycle from vehicle-cycle emissions. The [R&D GREET overview](https://www.energy.gov/cmei/rd-greet-life-cycle-assessment-model) describes broader lifecycle modelling. These links provide context, **not numerical defaults** for this repository. The bundled inventories are independent synthetic examples and make no GREET or ISO certification claim.
