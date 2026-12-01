"""Parameterized cradle-to-grave inventories and right-continuous event curves."""

from __future__ import annotations

import copy
import math

from .model import ScenarioError, _factor, _mapping, _text, _zero, number
from .us_units import KM_PER_MILE

KINDS = {"synthetic", "user", "public"}


def _required(obj, key, path):
    if key not in obj or obj[key] is None:
        raise ScenarioError(f"{path}.{key}: missing lifecycle inventory field; explicit sourced zero required when zero")
    return obj[key]


def _entry(value, path):
    entry = _mapping(value, path)
    result = number(_required(entry, "value", path), f"{path}.value")
    _text(_required(entry, "source", path), f"{path}.source")
    kind = _required(entry, "kind", path)
    if not isinstance(kind, str) or kind not in KINDS:
        raise ScenarioError(f"{path}.kind: expected synthetic, user or public")
    year = _required(entry, "year", path)
    if type(year) is not int or not 1900 <= year <= 2200:
        raise ScenarioError(f"{path}.year: expected integer 1900..2200")
    _text(_required(entry, "region", path), f"{path}.region")
    return result


def validate_inventory(vehicle, side):
    path = f"{side}.lifecycle"
    inventory = _mapping(_required(vehicle, "lifecycle", side), path)
    if type(_required(inventory, "schema_version", path)) is not int or inventory["schema_version"] != 1:
        raise ScenarioError(f"{path}.schema_version: expected integer 1")
    _text(_required(inventory, "boundary_id", path), f"{path}.boundary_id")
    lifetime = number(_required(inventory, "lifetime_km", path), f"{path}.lifetime_km")
    years = number(_required(inventory, "lifetime_years", path), f"{path}.lifetime_years")
    if lifetime <= 0 or years <= 0:
        raise ScenarioError(f"{path}: lifetime_km and lifetime_years must be positive")
    if _required(inventory, "energy_factor_scope", path) not in ("well_to_wheel", "split"):
        raise ScenarioError(f"{path}.energy_factor_scope: expected well_to_wheel or split")
    production = _mapping(_required(inventory, "production", path), f"{path}.production")
    try:
        production_total = math.fsum(_entry(_required(production, key, f"{path}.production"), f"{path}.production.{key}")
                                     for key in ("materials_kg", "assembly_kg", "battery_kg"))
    except OverflowError as exc:
        raise ScenarioError(f"{path}.production: emission total overflow") from exc
    if not math.isclose(production_total, vehicle["manufacturing_kg"], rel_tol=1e-10, abs_tol=1e-6):
        raise ScenarioError(f"{path}.production: sum {production_total:g} does not match manufacturing_kg {vehicle['manufacturing_kg']:g}; do not double-count production")
    for key in ("distribution_kg", "maintenance_kg_per_km"):
        _entry(_required(inventory, key, path), f"{path}.{key}")
    events = _required(inventory, "replacement_events", path)
    if not isinstance(events, list):
        raise ScenarioError(f"{path}.replacement_events: expected a list, explicitly [] when none")
    ids = set()
    for index, event in enumerate(events):
        event_path = f"{path}.replacement_events[{index}]"
        _mapping(event, event_path)
        ident = _text(_required(event, "id", event_path), f"{event_path}.id")
        if ident in ids:
            raise ScenarioError(f"{event_path}.id: duplicate replacement event {ident}")
        ids.add(ident)
        if "distance_mi" in event:
            raise ScenarioError(f"{event_path}: lifecycle event distances are canonical distance_km only")
        distance = number(_required(event, "distance_km", event_path), f"{event_path}.distance_km")
        if not 0 < distance <= lifetime:
            raise ScenarioError(f"{event_path}.distance_km: expected > 0 and <= declared lifetime_km")
        _text(_required(event, "category", event_path), f"{event_path}.category")
        _entry(_required(event, "emissions_kg", event_path), f"{event_path}.emissions_kg")
        if "cost" in event and event["cost"] is not None:
            number(event["cost"], f"{event_path}.cost")
    eol = _mapping(_required(inventory, "end_of_life", path), f"{path}.end_of_life")
    for key in ("processing_kg", "recycling_credit_kg"):
        _entry(_required(eol, key, f"{path}.end_of_life"), f"{path}.end_of_life.{key}")
    method = _required(eol, "allocation_method", f"{path}.end_of_life")
    if method not in ("cutoff", "avoided_burden"):
        raise ScenarioError(f"{path}.end_of_life.allocation_method: expected cutoff or avoided_burden")
    if method == "cutoff" and eol["recycling_credit_kg"]["value"] != 0:
        raise ScenarioError(f"{path}.end_of_life.recycling_credit_kg: cutoff allocation requires explicit zero credit")
    excluded = _required(inventory, "excluded_processes", path)
    if not isinstance(excluded, list) or any(not isinstance(v, str) or not v.strip() for v in excluded):
        raise ScenarioError(f"{path}.excluded_processes: expected a list of nonempty process names")
    if type(_required(inventory, "maintenance_cost_includes_replacements", path)) is not bool:
        raise ScenarioError(f"{path}.maintenance_cost_includes_replacements: expected true or false")
    if "lifetime_mi" in inventory:
        raise ScenarioError(f"{path}: lifecycle lifetime is canonical lifetime_km; do not mix distance declarations")
    return inventory


def _consumption(data, stage, side):
    return stage.get(f"{side}_energy_per_100km", data[side]["energy_per_100km"])


def _energy_rates(data, stage, side, index, scope):
    operation = upstream = 0.0
    sources = []
    for energy, amount in _consumption(data, stage, side).items():
        if not amount:
            continue
        factor = _factor(stage, side, energy, f"stages[{index}]")
        path = f"stages[{index}].{side}/factors.{energy}"
        if scope == "well_to_wheel":
            if "upstream_value" in factor:
                raise ScenarioError(f"{path}.upstream_value: overlaps bundled well_to_wheel factor; remove upstream_value")
            upstream_value = 0.0
        else:
            upstream_value = number(_required(factor, "upstream_value", path), f"{path}.upstream_value")
            _text(_required(factor, "upstream_source", path), f"{path}.upstream_source")
        operation += amount * factor["value"] / 100
        upstream += amount * upstream_value / 100
        sources.append({"stage_index": index, "energy": energy, "energy_factor_scope": scope,
                        "kind": factor.get("kind", factor.get("data_status", data.get("data_status", "unspecified"))),
                        "factor": copy.deepcopy(factor)})
    return operation, upstream, sources


def _initial_breakdown(inventory):
    production = inventory["production"]
    split = inventory["energy_factor_scope"] == "split"
    return {
        "materials": production["materials_kg"]["value"],
        "assembly": production["assembly_kg"]["value"],
        "initial_battery": production["battery_kg"]["value"],
        "distribution": inventory["distribution_kg"]["value"],
        "energy_total": 0.0, "energy_operation": 0.0 if split else None,
        "energy_upstream": 0.0 if split else None, "maintenance": 0.0,
        "replacements": 0.0, "end_of_life_processing": 0.0,
        "recycling_credit": 0.0, "total": 0.0,
    }


def _total(breakdown):
    try:
        return math.fsum(breakdown[key] for key in ("materials", "assembly", "initial_battery", "distribution", "energy_total",
                                                   "maintenance", "replacements", "end_of_life_processing", "recycling_credit"))
    except OverflowError as exc:
        raise ScenarioError("lifecycle: emission total overflow") from exc


def analyze_lifecycle(data, *, horizon_km=None, lang="zh", units="metric"):
    inventories = {side: validate_inventory(data[side], side) for side in ("baseline", "improved")}
    base, improved = inventories["baseline"], inventories["improved"]
    for key in ("boundary_id", "energy_factor_scope", "lifetime_km", "lifetime_years"):
        if base[key] != improved[key]:
            raise ScenarioError(f"improved.lifecycle.{key}: must match baseline lifecycle for the same comparison")
    if base["end_of_life"]["allocation_method"] != improved["end_of_life"]["allocation_method"]:
        raise ScenarioError("improved.lifecycle.end_of_life.allocation_method: must match baseline")
    normalize_exclusions = lambda values: {value.strip().casefold() for value in values}
    if normalize_exclusions(base["excluded_processes"]) != normalize_exclusions(improved["excluded_processes"]):
        raise ScenarioError("improved.lifecycle.excluded_processes: must match baseline declared accounting exclusions")
    if "evaluation_years" in data:
        if not math.isclose(data["evaluation_years"], base["lifetime_years"], rel_tol=1e-12, abs_tol=1e-9):
            raise ScenarioError("evaluation_years: must match lifecycle lifetime_years; horizon_km controls shorter observations")
    else:
        data["evaluation_years"] = base["lifetime_years"]
    lifetime = base["lifetime_km"]
    full_horizon = math.fsum(s["distance_km"] for s in data["stages"])
    if not math.isclose(full_horizon, lifetime, rel_tol=1e-12, abs_tol=1e-6):
        raise ScenarioError(f"stages: full stage distances {full_horizon:g} must sum to lifecycle lifetime_km {lifetime:g}")
    horizon = lifetime if horizon_km is None else number(horizon_km, "horizon_km")
    if not 0 < horizon <= lifetime:
        raise ScenarioError(f"horizon_km: expected > 0 and <= {lifetime:g}")
    # An explicitly shortened observation must never receive disposal/credits.
    full = horizon == lifetime
    scope = base["energy_factor_scope"]
    breakdown = {side: _initial_breakdown(inv) for side, inv in inventories.items()}
    totals = {side: _total(values) for side, values in breakdown.items()}
    stage_ends = []
    distance = 0.0
    rate_table = []
    sources = {"baseline": [], "improved": []}
    for index, stage in enumerate(data["stages"]):
        distance += stage["distance_km"]
        stage_ends.append(lifetime if index == len(data["stages"]) - 1 else distance)
        rates = {}
        for side in inventories:
            op, upstream, provenance = _energy_rates(data, stage, side, index, scope)
            rates[side] = (op, upstream)
            sources[side].extend(provenance)
        rate_table.append(rates)
    events = {}
    for side, inventory in inventories.items():
        for event in inventory["replacement_events"]:
            if event["distance_km"] <= horizon:
                events.setdefault(float(event["distance_km"]), []).append({**copy.deepcopy(event), "vehicle": side, "type": "replacement"})
        if full:
            eol = inventory["end_of_life"]
            events.setdefault(float(lifetime), []).append({"vehicle": side, "type": "end_of_life", "id": "end-of-life",
                "processing_kg": eol["processing_kg"]["value"], "recycling_credit_kg": eol["recycling_credit_kg"]["value"]})
    breaks = sorted({0.0, horizon, *(x for x in stage_ends if x < horizon), *events})
    points = []
    timeline = []
    segments = []
    isolated = []
    intervals = []
    jump_crossovers = []
    latest_negative_end = 0.0
    any_negative = totals["baseline"] - totals["improved"] < -1e-8

    def point(km, position, point_totals):
        return {"distance_km": km, "baseline_kg": point_totals["baseline"], "improved_kg": point_totals["improved"],
                "net_abatement_kg": point_totals["baseline"] - point_totals["improved"], "event_position": position}

    points.append(point(0.0, "after_events", totals))
    timeline.append({**points[-1], "events": [], "note": "Manufacturing once plus distribution at distance zero"})
    for start, end in zip(breaks, breaks[1:]):
        index = next(i for i, limit in enumerate(stage_ends) if start < limit)
        length = end - start
        start_totals = dict(totals)
        d0 = totals["baseline"] - totals["improved"]
        carbon_rates = {}
        for side, inventory in inventories.items():
            op, upstream = rate_table[index][side]
            energy_rate = op + upstream
            maintenance_rate = inventory["maintenance_kg_per_km"]["value"]
            values = breakdown[side]
            values["energy_total"] += energy_rate * length
            if scope == "split":
                values["energy_operation"] += op * length
                values["energy_upstream"] += upstream * length
            values["maintenance"] += maintenance_rate * length
            carbon_rates[side] = energy_rate + maintenance_rate
            totals[side] = _total(values)
        before = dict(totals)
        d1 = before["baseline"] - before["improved"]
        at_end = events.get(end, [])
        if at_end:
            points.append(point(end, "before_events", before))
            for event in at_end:
                values = breakdown[event["vehicle"]]
                if event["type"] == "replacement":
                    values["replacements"] += event["emissions_kg"]["value"]
                else:
                    values["end_of_life_processing"] += event["processing_kg"]
                    values["recycling_credit"] -= event["recycling_credit_kg"]
            totals = {side: _total(values) for side, values in breakdown.items()}
        after_diff = totals["baseline"] - totals["improved"]
        if not all(math.isfinite(v) for v in (*totals.values(), *carbon_rates.values())):
            raise ScenarioError(f"lifecycle timeline at {end:g} km: emission calculation overflow")
        if _zero(d0) and _zero(d1):
            interval = {"start_km": start, "end_km": end, "start_inclusive": True,
                        "end_inclusive": not at_end or _zero(after_diff)}
            if intervals and _zero(intervals[-1]["end_km"] - start):
                intervals[-1]["end_km"] = end
                intervals[-1]["end_inclusive"] = interval["end_inclusive"]
            else:
                intervals.append(interval)
        else:
            if _zero(d0):
                isolated.append(start)
            if d0 * d1 < 0 and not _zero(d0) and not _zero(d1):
                isolated.append(start + length * (-d0) / (d1 - d0))
            if _zero(d1) and (not at_end or _zero(after_diff)):
                isolated.append(end)
        if at_end and _zero(after_diff):
            isolated.append(end)
        if d0 < -1e-8 or d1 < -1e-8:
            any_negative = True
            latest_negative_end = max(latest_negative_end, end if d1 <= 1e-8 else start + length * (-d0) / (d1 - d0))
        if after_diff < -1e-8:
            any_negative = True
            latest_negative_end = max(latest_negative_end, end)
        if at_end:
            if d1 * after_diff < 0 and not _zero(d1) and not _zero(after_diff):
                jump_crossovers.append({"distance_km": end, "net_abatement_before_kg": d1,
                    "net_abatement_after_kg": after_diff,
                    "direction": "improved_becomes_lower" if after_diff > 0 else "improved_becomes_higher",
                    "exact_equality": False, "events": copy.deepcopy(at_end)})
            timeline.append({**point(end, "before_events", before), "events": []})
        points.append(point(end, "after_events", totals))
        timeline.append({**points[-1], "events": copy.deepcopy(at_end)})
        segments.append({"stage_index": index, "stage_name": data["stages"][index].get("name", f"Stage {index + 1}"),
            "start_km": start, "end_km": end, "distance_km": length,
            "baseline_kg_per_km": carbon_rates["baseline"], "improved_kg_per_km": carbon_rates["improved"],
            "baseline_use_kg": sum(rate_table[index]["baseline"]) * length,
            "improved_use_kg": sum(rate_table[index]["improved"]) * length,
            "baseline_maintenance_kg": inventories["baseline"]["maintenance_kg_per_km"]["value"] * length,
            "improved_maintenance_kg": inventories["improved"]["maintenance_kg_per_km"]["value"] * length,
            "baseline_start_kg": start_totals["baseline"], "improved_start_kg": start_totals["improved"],
            "baseline_total_before_events_kg": before["baseline"], "improved_total_before_events_kg": before["improved"],
            "baseline_total_kg": totals["baseline"], "improved_total_kg": totals["improved"],
            "net_abatement_kg": after_diff, "event_count_at_end": len(at_end)})
    def in_interval(value, interval):
        return interval["start_km"] - 1e-8 <= value < interval["end_km"] - 1e-8 or (_zero(value - interval["end_km"]) and interval["end_inclusive"])
    equality = []
    for value in sorted(isolated):
        if any(in_interval(value, interval) for interval in intervals):
            continue
        if not equality or not _zero(value - equality[-1]):
            equality.append(value)
    final_net = totals["baseline"] - totals["improved"]
    sustained = None if final_net < -1e-8 else latest_negative_end if any_negative else 0.0
    scale = KM_PER_MILE if units == "us" else 1
    for values in breakdown.values():
        values["total"] = _total(values)
    status = ("Break-even reached within horizon" if equality or intervals else "No equality within horizon") if lang == "en" else ("期内已持平" if equality or intervals else "期内未持平")
    return {"schema_version": 1, "scenario_id": data["scenario_id"],
        "units": {"distance": "km", "emissions": "kg CO2e/vehicle", "net_abatement": "kg CO2e/vehicle"},
        "horizon_km": horizon, "equality_points_km": equality, "equality_intervals_km": intervals,
        "jump_crossovers": jump_crossovers, "sustained_breakeven_km": sustained,
        "sustained_breakeven_scope": "Right-continuous cumulative values through the supplied horizon; equality included",
        "status": status, "language": lang,
        "display": {"distance_unit": "mi" if units == "us" else "km", "horizon_distance": horizon / scale,
                    "equality_points": [v / scale for v in equality],
                    "equality_intervals": [{"start": i["start_km"] / scale, "end": i["end_km"] / scale,
                                            "end_inclusive": i["end_inclusive"]} for i in intervals],
                    "sustained_breakeven_distance": None if sustained is None else sustained / scale},
        "baseline_total_kg": totals["baseline"], "improved_total_kg": totals["improved"], "net_abatement_kg": final_net,
        "vehicle_count": data.get("vehicle_count", 1), "evaluation_years": data.get("evaluation_years", 1),
        "currency": data.get("currency", "CNY"), "segments": segments, "points": points, "timeline": timeline,
        "lifecycle_breakdown_kg": breakdown, "lifecycle_sources": sources,
        "lifecycle_metadata": {"boundary_id": base["boundary_id"], "allocation_method": base["end_of_life"]["allocation_method"],
            "energy_factor_scope": scope, "inventory_coverage": "complete", "coverage": "complete" if full else "observation_period",
            "horizon_status": "full_lifetime" if full else "observation_period", "lifetime_km": lifetime,
            "lifetime_years": base["lifetime_years"], "end_of_life_applied": full,
            "excluded_processes": {side: copy.deepcopy(inv["excluded_processes"]) for side, inv in inventories.items()},
            "method_note": "Parameterized inventory under declared exclusions; not GREET output or ISO-verified LCA"},
        "input": data}
