"""Explicit US customary input adapter; the calculation core remains SI."""

from __future__ import annotations

import copy

from .model import ScenarioError, _mapping, _text, number

KM_PER_MILE = 1.609344
LITERS_PER_US_GALLON = 3.785411784
METRIC_TONNES_PER_SHORT_TON = 0.90718474


def consumption_to_metric(value: float, unit: str) -> float:
    """Energy/100 mi to canonical energy/100 km; US gallons become litres."""
    return number(value, "US consumption") * (LITERS_PER_US_GALLON if unit == "USgal" else 1) / KM_PER_MILE


def consumption_to_us(value: float, unit: str) -> float:
    """Inverse conversion; canonical litres become US gallons."""
    return number(value, "metric consumption") * KM_PER_MILE / (LITERS_PER_US_GALLON if unit == "L" else 1)


def normalize_us_scenario(data: dict) -> dict:
    """Convert input_units='us' once, preserving the exact original input.

    Manufacturing stays kg CO2e/vehicle. US liquid volumes use USgal, never
    imperial gallons. Factor numerators and boundaries are never relabelled.
    """
    _mapping(data, "scenario")
    mode = data.get("input_units", "metric")
    if mode not in ("us", "metric"):
        raise ScenarioError("input_units: expected us or metric")
    if mode == "metric":
        return copy.deepcopy(data)
    result = copy.deepcopy(data)
    units_by_energy = {}
    original_units = {}
    for side in ("baseline", "improved"):
        # Detach each entry: deepcopy of the whole input preserves aliases in
        # Python API inputs, unlike a JSON round trip.
        vehicle = copy.deepcopy(_mapping(result.get(side), side))
        result[side] = vehicle
        if "energy_per_100km" in vehicle:
            raise ScenarioError(f"{side}: US input must use energy_per_100mi only")
        units = _mapping(vehicle.get("energy_units"), f"{side}.energy_units")
        original_units[side] = dict(units)
        for energy, unit in units.items():
            _text(unit, f"{side}.energy_units.{energy}")
            if unit not in ("USgal", "kWh", "kg", "MJ"):
                raise ScenarioError(f"{side}.energy_units.{energy}: US input supports USgal, kWh, kg or MJ; gallons must explicitly be USgal")
            if energy in units_by_energy and units_by_energy[energy] != unit:
                raise ScenarioError(f"{side}.energy_units.{energy}: US energy units must match across vehicles")
            units_by_energy[energy] = unit
        consumption = _mapping(vehicle.pop("energy_per_100mi", None), f"{side}.energy_per_100mi")
        converted = {}
        for energy, value in consumption.items():
            if energy not in units:
                raise ScenarioError(f"{side}.energy_units.{energy}: missing unit")
            converted[energy] = consumption_to_metric(value, units[energy])
        vehicle["energy_per_100km"] = converted
        vehicle["energy_units"] = {energy: "L" if unit == "USgal" else unit for energy, unit in units.items()}
    stages = result.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ScenarioError("stages: expected a non-empty list")
    for index, stage in enumerate(stages):
        path = f"stages[{index}]"
        stage = copy.deepcopy(_mapping(stage, path))
        stages[index] = stage
        if "distance_km" in stage:
            raise ScenarioError(f"{path}: US input must use distance_mi only")
        stage["distance_km"] = number(stage.pop("distance_mi", None), f"{path}.distance_mi") * KM_PER_MILE
        for side in ("baseline", "improved"):
            if f"{side}_energy_per_100km" in stage:
                raise ScenarioError(f"{path}: US input must use {side}_energy_per_100mi")
            key = f"{side}_energy_per_100mi"
            if key in stage:
                values = _mapping(stage.pop(key), f"{path}.{key}")
                converted = {}
                for energy, value in values.items():
                    if energy not in original_units[side]:
                        raise ScenarioError(f"{path}.{key}.{energy}: missing vehicle energy unit")
                    converted[energy] = consumption_to_metric(value, original_units[side][energy])
                stage[f"{side}_energy_per_100km"] = converted
        for key in ("factors", "baseline_factors", "improved_factors"):
            if key not in stage:
                continue
            factors = copy.deepcopy(_mapping(stage[key], f"{path}.{key}"))
            stage[key] = factors
            for energy, factor in factors.items():
                factor = copy.deepcopy(_mapping(factor, f"{path}.{key}.{energy}"))
                factors[energy] = factor
                if units_by_energy.get(energy) == "USgal":
                    unit = _text(factor.get("unit"), f"{path}.{key}.{energy}.unit").replace("CO₂e", "CO2e")
                    if unit != "kg CO2e/USgal":
                        raise ScenarioError(f"{path}.{key}.{energy}.unit: expected kg CO2e/USgal")
                    factor["value"] = number(factor.get("value"), f"{path}.{key}.{energy}.value") / LITERS_PER_US_GALLON
                    if "upstream_value" in factor and factor["upstream_value"] is not None:
                        factor["upstream_value"] = number(factor["upstream_value"], f"{path}.{key}.{energy}.upstream_value") / LITERS_PER_US_GALLON
                    factor["unit"] = "kg CO2e/L"
    result["input_units"] = "metric"
    result["original_input"] = copy.deepcopy(data)
    result["unit_conversion"] = {
        "from": "us", "to": "metric", "km_per_mile": KM_PER_MILE,
        "liters_per_US_gallon": LITERS_PER_US_GALLON,
        "emissions_mass": "kg CO2e unchanged; fleet abatement_t always metric tonnes",
    }
    return result
