"""Piecewise-linear emissions, preserving all equality sets in the horizon."""

from __future__ import annotations

import copy
import math
from typing import Any


class ScenarioError(ValueError):
    """Invalid input with a JSON-style path to the offending field."""


def number(value: Any, path: str, *, minimum: float | None = 0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScenarioError(f"{path}: expected a finite number")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ScenarioError(f"{path}: number is too large") from exc
    if not math.isfinite(value) or (minimum is not None and value < minimum):
        raise ScenarioError(f"{path}: expected a finite number >= {minimum}")
    return value


def _text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ScenarioError(f"{path}: expected a non-empty string")
    return value


def _mapping(value: Any, path: str) -> dict:
    if not isinstance(value, dict):
        raise ScenarioError(f"{path}: expected an object")
    return value


def _factor(stage: dict, side: str, energy: str, path: str) -> dict:
    overrides = stage.get(f"{side}_factors", {})
    if energy in overrides:
        return _mapping(overrides[energy], f"{path}.{side}_factors.{energy}")
    factors = stage.get("factors", {})
    if energy not in factors:
        raise ScenarioError(f"{path}.factors.{energy}: missing factor for nonzero {side} consumption")
    return _mapping(factors[energy], f"{path}.factors.{energy}")


def validate(data: dict) -> dict:
    """Validate and copy input. Unknown metadata is retained for traceability."""
    _mapping(data, "scenario")
    from .us_units import normalize_us_scenario
    data = normalize_us_scenario(data)
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ScenarioError("schema_version: expected integer 1")
    _text(data.get("scenario_id"), "scenario_id")
    _text(data.get("currency", "CNY"), "currency")
    if "currency_year" in data and (type(data["currency_year"]) is not int or not 1900 <= data["currency_year"] <= 2200):
        raise ScenarioError("currency_year: expected integer year 1900..2200")
    count = number(data.get("vehicle_count", 1), "vehicle_count")
    if not count.is_integer() or count < 1:
        raise ScenarioError("vehicle_count: expected positive integer")
    if number(data.get("evaluation_years", 1), "evaluation_years") <= 0:
        raise ScenarioError("evaluation_years: expected > 0")
    all_units: dict[str, str] = {}
    for side in ("baseline", "improved"):
        vehicle = _mapping(data.get(side), side)
        _text(vehicle.get("name"), f"{side}.name")
        if "powertrain" in vehicle and vehicle["powertrain"] not in ("ICE", "BEV", "HEV", "PHEV", "FCEV", "other"):
            raise ScenarioError(f"{side}.powertrain: expected ICE, BEV, HEV, PHEV, FCEV or other")
        number(vehicle.get("manufacturing_kg"), f"{side}.manufacturing_kg")
        energy = _mapping(vehicle.get("energy_per_100km"), f"{side}.energy_per_100km")
        units = _mapping(vehicle.get("energy_units"), f"{side}.energy_units")
        if not energy:
            raise ScenarioError(f"{side}.energy_per_100km: must contain at least one energy")
        # A stage may introduce an energy that has no default consumption.
        # Register all declared units, not only the default consumption keys.
        for fuel, declared_unit in units.items():
            _text(fuel, f"{side}.energy_units key")
            unit = _text(declared_unit, f"{side}.energy_units.{fuel}")
            if fuel in all_units and all_units[fuel] != unit:
                raise ScenarioError(f"{side}.energy_units.{fuel}: unit differs from baseline")
            all_units[fuel] = unit
        for fuel, amount in energy.items():
            _text(fuel, f"{side}.energy_per_100km key")
            number(amount, f"{side}.energy_per_100km.{fuel}")
            _text(units.get(fuel), f"{side}.energy_units.{fuel}")
    stages = data.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ScenarioError("stages: expected a non-empty list")
    boundaries = set()
    total_distance = 0.0
    for index, stage in enumerate(stages):
        path = f"stages[{index}]"
        _mapping(stage, path)
        distance = number(stage.get("distance_km"), f"{path}.distance_km")
        if distance <= 0:
            raise ScenarioError(f"{path}.distance_km: expected > 0")
        total_distance += distance
        for key in ("factors", "baseline_factors", "improved_factors"):
            if key in stage:
                _mapping(stage[key], f"{path}.{key}")
        for side in ("baseline", "improved"):
            energy = stage.get(f"{side}_energy_per_100km", data[side]["energy_per_100km"])
            _mapping(energy, f"{path}.{side}_energy_per_100km")
            for fuel, amount in energy.items():
                amount = number(amount, f"{path}.{side}_energy_per_100km.{fuel}")
                if fuel not in data[side]["energy_units"]:
                    raise ScenarioError(f"{path}.{side}_energy_per_100km.{fuel}: missing vehicle energy unit")
                if amount == 0:
                    continue
                factor = _factor(stage, side, fuel, path)
                factor_path = f"{path}.{side}/factors.{fuel}"
                number(factor.get("value"), f"{factor_path}.value")
                expected = f"kg CO2e/{all_units[fuel]}"
                if _text(factor.get("unit"), f"{factor_path}.unit").replace("CO₂e", "CO2e") != expected:
                    raise ScenarioError(f"{factor_path}.unit: expected {expected}")
                for field in ("source", "region", "boundary"):
                    _text(factor.get(field), f"{factor_path}.{field}")
                year = factor.get("year")
                if type(year) is not int or not 1900 <= year <= 2200:
                    raise ScenarioError(f"{factor_path}.year: expected integer year 1900..2200")
                boundaries.add(factor["boundary"])
    if len(boundaries) > 1:
        raise ScenarioError("stages: factor boundary must be identical for both vehicles and all stages")
    if not math.isfinite(total_distance):
        raise ScenarioError("stages: cumulative distance overflow")
    return copy.deepcopy(data)


def _zero(value: float) -> bool:
    return abs(value) <= 1e-8


def _rate(data: dict, stage: dict, side: str, path: str) -> float:
    consumption = stage.get(f"{side}_energy_per_100km", data[side]["energy_per_100km"])
    return math.fsum(
        amount * _factor(stage, side, fuel, path)["value"] / 100
        for fuel, amount in consumption.items() if amount != 0
    )


def analyze(data: dict, *, horizon_km: float | None = None, lang: str = "zh", units: str = "metric") -> dict:
    """Compare same-distance total emissions over a finite observation horizon.

    Sustained break-even includes equality and means the improved vehicle is never
    worse again *within the supplied horizon*. No post-horizon extrapolation.
    """
    if lang not in ("zh", "en"):
        raise ScenarioError("lang: expected en or zh")
    if units not in ("metric", "us"):
        raise ScenarioError("units: expected metric or us")
    data = validate(data)
    if any("lifecycle" in data[side] for side in ("baseline", "improved")):
        from .lifecycle import analyze_lifecycle
        return analyze_lifecycle(data, horizon_km=horizon_km, lang=lang, units=units)
    full_horizon = sum(s["distance_km"] for s in data["stages"])
    horizon = full_horizon if horizon_km is None else number(horizon_km, "horizon_km")
    if not 0 < horizon <= full_horizon:
        raise ScenarioError(f"horizon_km: must be > 0 and <= {full_horizon:g}")
    baseline = float(data["baseline"]["manufacturing_kg"])
    improved = float(data["improved"]["manufacturing_kg"])
    points = [{"distance_km": 0.0, "baseline_kg": baseline, "improved_kg": improved,
               "net_abatement_kg": baseline - improved}]
    segments = []
    equality_points: list[float] = []
    intervals: list[dict] = []
    latest_negative_end = 0.0
    any_negative = False
    distance = 0.0
    for i, stage in enumerate(data["stages"]):
        length = min(stage["distance_km"], horizon - distance)
        if length <= 0:
            break
        start = distance
        end = distance + length
        rate_b = _rate(data, stage, "baseline", f"stages[{i}]")
        rate_i = _rate(data, stage, "improved", f"stages[{i}]")
        d0 = baseline - improved
        next_b = baseline + rate_b * length
        next_i = improved + rate_i * length
        d1 = next_b - next_i
        if not all(math.isfinite(x) for x in (rate_b, rate_i, next_b, next_i, d1)):
            raise ScenarioError(f"stages[{i}]: emission calculation overflow")
        if _zero(d0) and _zero(d1):
            if intervals and _zero(intervals[-1]["end_km"] - start):
                intervals[-1]["end_km"] = end
            else:
                intervals.append({"start_km": start, "end_km": end})
        else:
            if _zero(d0):
                equality_points.append(start)
            if _zero(d1):
                equality_points.append(end)
            if d0 * d1 < 0 and not _zero(d0) and not _zero(d1):
                equality_points.append(start + length * (-d0) / (d1 - d0))
        if d0 < -1e-8 or d1 < -1e-8:
            any_negative = True
            negative_end = end if d1 <= 1e-8 else start + length * (-d0) / (d1 - d0)
            latest_negative_end = max(latest_negative_end, negative_end)
        segments.append({
            "stage_index": i, "stage_name": stage.get("name", f"Stage {i + 1}"),
            "start_km": start, "end_km": end, "distance_km": length,
            "baseline_kg_per_km": rate_b, "improved_kg_per_km": rate_i,
            "baseline_use_kg": rate_b * length, "improved_use_kg": rate_i * length,
            "baseline_total_kg": next_b, "improved_total_kg": next_i,
            "net_abatement_kg": d1,
        })
        distance, baseline, improved = end, next_b, next_i
        points.append({"distance_km": end, "baseline_kg": baseline, "improved_kg": improved,
                       "net_abatement_kg": d1})
    isolated = []
    for point in sorted(equality_points):
        if any(interval["start_km"] - 1e-8 <= point <= interval["end_km"] + 1e-8 for interval in intervals):
            continue
        if not isolated or not _zero(point - isolated[-1]):
            isolated.append(point)
    sustained = None if baseline - improved < -1e-8 else latest_negative_end if any_negative else 0.0
    from .us_units import KM_PER_MILE
    scale = KM_PER_MILE if units == "us" else 1
    status = ("Break-even reached within horizon" if isolated or intervals else "No equality within horizon") if lang == "en" else ("期内已持平" if isolated or intervals else "期内未持平")
    return {
        "schema_version": 1,
        "scenario_id": data["scenario_id"],
        "units": {"distance": "km", "emissions": "kg CO2e/vehicle", "net_abatement": "kg CO2e/vehicle"},
        "horizon_km": horizon,
        "equality_points_km": isolated,
        "equality_intervals_km": intervals,
        "sustained_breakeven_km": sustained,
        "sustained_breakeven_scope": "Through the supplied observation horizon only; equality included",
        "status": status,
        "language": lang,
        "display": {
            "distance_unit": "mi" if units == "us" else "km",
            "horizon_distance": horizon / scale,
            "equality_points": [point / scale for point in isolated],
            "equality_intervals": [{"start": p["start_km"] / scale, "end": p["end_km"] / scale} for p in intervals],
            "sustained_breakeven_distance": None if sustained is None else sustained / scale,
        },
        "baseline_total_kg": baseline,
        "improved_total_kg": improved,
        "net_abatement_kg": baseline - improved,
        "vehicle_count": data.get("vehicle_count", 1),
        "evaluation_years": data.get("evaluation_years", 1),
        "currency": data.get("currency", "CNY"),
        "segments": segments,
        "points": points,
        "input": data,
    }
