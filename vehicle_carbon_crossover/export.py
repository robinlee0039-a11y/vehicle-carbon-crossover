"""Portable report exports; no plotting or spreadsheet dependencies."""

from __future__ import annotations

import csv
import json
import math
from html import escape
from pathlib import Path

from .model import ScenarioError, number


def write_report(result: dict, directory: str | Path) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (directory / "segments.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result["segments"][0]))
        writer.writeheader()
        writer.writerows(result["segments"])
    (directory / "crossover.svg").write_text(svg_chart(result), encoding="utf-8")


def fleet_measure(result: dict, *, upfront_cost: float, net_cost: float,
                  measure_id: str | None = None, group: str = "vehicle-retrofit") -> dict:
    """Convert per-vehicle kg to whole-fleet tonnes; costs are whole-measure inputs."""
    upfront_cost = number(upfront_cost, "upfront_cost")
    net_cost = number(net_cost, "net_cost", minimum=None)
    for field, value in (("measure_id", measure_id), ("group", group)):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ScenarioError(f"{field}: expected a non-empty string")
    tonnes = result["net_abatement_kg"] / 1000 * result["vehicle_count"]
    if not math.isfinite(tonnes):
        raise ScenarioError("fleet abatement overflow")
    if tonnes < 0:
        raise ScenarioError("fleet measure has negative net abatement; cannot export as an abatement investment")
    measure = {
        "id": measure_id or result["scenario_id"], "group": group,
        "name": result["input"]["improved"]["name"],
        "upfront_cost": upfront_cost, "net_cost": net_cost,
        "abatement_t": tonnes, "scenario_id": result["scenario_id"],
        "vehicle_count": result["vehicle_count"], "evaluation_years": result["evaluation_years"],
        "currency": result["currency"],
    }
    if "currency_year" in result["input"]:
        measure["currency_year"] = result["input"]["currency_year"]
    return measure


def write_fleet_csv(measure: dict, destination: str | Path) -> None:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(measure))
        writer.writeheader()
        writer.writerow(measure)


def svg_chart(result: dict) -> str:
    width, height = 1000, 600
    left, right, top, bottom = 95, 55, 125, 95
    plot_w, plot_h = width - left - right, height - top - bottom
    max_km = result["horizon_km"]
    max_emission = max(max(p["baseline_kg"], p["improved_kg"]) for p in result["points"]) * 1.12 or 1
    def x(km):
        return left + km / max_km * plot_w
    def y(kg):
        return height - bottom - kg / max_emission * plot_h
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">Vehicle carbon crossover</title>',
        f'<desc id="desc">{escape(result["scenario_id"])}. Net abatement {result["net_abatement_kg"]:.2f} kg CO2e per vehicle. Equality points and intervals shown within observation horizon.</desc>',
        '<rect width="100%" height="100%" fill="#f7f6f0"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" fill="#152f31">',
        '<text x="45" y="43" font-size="25" font-weight="700">When does the investment save carbon?</text>',
        f'<text x="45" y="70" font-size="14">Scenario: {escape(result["scenario_id"])}</text>',
        f'<text x="45" y="94" font-size="13">Baseline: {escape(result["input"]["baseline"]["name"])}</text>',
        f'<text x="480" y="94" font-size="13">Improved: {escape(result["input"]["improved"]["name"])}</text>',
    ]
    for tick in range(6):
        value = max_emission * tick / 5
        py = y(value)
        elements.extend([
            f'<line x1="{left}" y1="{py:.2f}" x2="{width-right}" y2="{py:.2f}" stroke="#d9dfd9"/>',
            f'<text x="{left-12}" y="{py+5:.2f}" text-anchor="end" font-size="12">{value:,.0f}</text>',
            f'<text x="{x(max_km*tick/5):.2f}" y="{height-bottom+25}" text-anchor="middle" font-size="12">{max_km*tick/5:,.0f}</text>',
        ])
    for interval in result["equality_intervals_km"]:
        elements.append(f'<rect x="{x(interval["start_km"]):.2f}" y="{top}" width="{x(interval["end_km"])-x(interval["start_km"]):.2f}" height="{plot_h}" fill="#e2a442" opacity=".14"/>')
    for key, color in (("baseline_kg", "#6b7783"), ("improved_kg", "#087e79")):
        coords = " ".join(f'{x(p["distance_km"]):.2f},{y(p[key]):.2f}' for p in result["points"])
        elements.append(f'<polyline points="{coords}" stroke="{color}" stroke-width="3" fill="none"/>')
    for km in result["equality_points_km"]:
        for segment in result["segments"]:
            if segment["start_km"] - 1e-8 <= km <= segment["end_km"] + 1e-8:
                kg = segment["baseline_total_kg"] - (segment["end_km"] - km) * segment["baseline_kg_per_km"]
                break
        elements.extend([
            f'<line x1="{x(km):.2f}" y1="{top}" x2="{x(km):.2f}" y2="{height-bottom}" stroke="#bc7332" stroke-dasharray="5 5"/>',
            f'<circle cx="{x(km):.2f}" cy="{y(kg):.2f}" r="5" fill="#bc7332"/>',
            f'<text x="{x(km)+8:.2f}" y="{top+18}" fill="#8a4a18" font-size="12">{km:,.0f} km</text>',
        ])
    elements.extend([
        f'<line x1="{left}" y1="{height-bottom}" x2="{width-right}" y2="{height-bottom}" stroke="#152f31"/>',
        f'<text x="{left}" y="{top-12}" font-size="12">Cumulative kg CO2e / vehicle</text>',
        f'<text x="{width-right}" y="{height-bottom+46}" text-anchor="end" font-size="12">Distance (km)</text>',
        f'<text x="45" y="{height-28}" font-size="15" font-weight="600">At {max_km:,.0f} km: {result["net_abatement_kg"]:,.2f} kg CO2e net abatement / vehicle</text>',
        '<line x1="630" y1="565" x2="660" y2="565" stroke="#6b7783" stroke-width="3"/><text x="669" y="570" font-size="12">Baseline</text>',
        '<line x1="780" y1="565" x2="810" y2="565" stroke="#087e79" stroke-width="3"/><text x="819" y="570" font-size="12">Improved</text>',
        '</g></svg>',
    ])
    return "\n".join(elements) + "\n"
