"""Portable report exports; no plotting or spreadsheet dependencies."""

from __future__ import annotations

import csv
import json
import math
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import textwrap
from html import escape
from pathlib import Path

from .model import ScenarioError, number
from .us_units import KM_PER_MILE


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
    lifecycle = result.get("lifecycle_metadata")
    if lifecycle:
        if lifecycle["coverage"] != "complete" or lifecycle["horizon_status"] != "full_lifetime":
            raise ScenarioError("fleet export: truncated or incomplete lifecycle results cannot be exported as complete cradle_to_grave savings")
        if not math.isclose(result["evaluation_years"], lifecycle["lifetime_years"], rel_tol=1e-12, abs_tol=1e-9):
            raise ScenarioError("fleet export: evaluation_years must match lifecycle lifetime_years")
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
    if lifecycle:
        measure.update({"emissions_basis": "cradle_to_grave", "lifecycle_boundary_id": lifecycle["boundary_id"],
                        "lifecycle_allocation_method": lifecycle["allocation_method"],
                        "lifecycle_energy_factor_scope": lifecycle["energy_factor_scope"],
                        "lifecycle_coverage": "complete", "lifetime_km": lifecycle["lifetime_km"]})
    return measure


def write_fleet_csv(measure: dict, destination: str | Path) -> None:
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(measure))
        writer.writeheader()
        row = dict(measure)
        # The optimizer accepts up to eight decimal places. Canonical JSON and
        # model results keep their higher precision; only exchange CSV rounds.
        for key in ("upfront_cost", "net_cost", "abatement_t", "evaluation_years", "lifetime_km"):
            if key not in row:
                continue
            value = Decimal(str(row[key]))
            with localcontext() as context:
                context.prec = max(28, len(value.as_tuple().digits) + abs(value.as_tuple().exponent) + 10)
                rounded = value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_EVEN)
            text = format(rounded, "f")
            row[key] = "0" if rounded == 0 else text.rstrip("0").rstrip(".")
        writer.writerow(row)


def svg_chart(result: dict) -> str:
    lifecycle = result.get("lifecycle_metadata")
    en = result.get("language", "zh") == "en"
    footer_lines = []
    if lifecycle:
        caption = (f'Lifecycle: {lifecycle["coverage"]}; boundary: {lifecycle["boundary_id"]}; allocation: {lifecycle["allocation_method"]}; energy: {lifecycle["energy_factor_scope"]}' if en else
                   f'生命周期: {lifecycle["coverage"]}；边界: {lifecycle["boundary_id"]}；分配: {lifecycle["allocation_method"]}；能源: {lifecycle["energy_factor_scope"]}')
        footer_lines.extend(textwrap.wrap(caption, width=135))
        for side, exclusions in lifecycle["excluded_processes"].items():
            label = f'{side} excluded processes' if en else ("基准车排除项" if side == "baseline" else "改进车排除项")
            footer_lines.extend(textwrap.wrap(f'{label}: {", ".join(exclusions) if exclusions else ("none declared" if en else "无声明排除项")}', width=135))
        footer_lines.append("Vertical steps are event jumps; equality markers never interpolate across jumps. Declared-scope model, not ISO verification." if en else "垂直线为事件跳变，真实持平标记不在跳变之间插值。模型仅按声明范围计算，未经过 ISO 核验。")
    extra_height = 25 + len(footer_lines) * 19 if footer_lines else 0
    width, height = 1000, 600 + extra_height
    left, right, top, bottom = 95, 55, 125, 95 + extra_height
    plot_w, plot_h = width - left - right, height - top - bottom
    max_km = result["horizon_km"]
    display_unit = result.get("display", {}).get("distance_unit", "km")
    distance_scale = KM_PER_MILE if display_unit == "mi" else 1
    heading = "When does the investment save carbon?" if en else "车辆改进从何时开始净减碳？"
    baseline_label, improved_label = ("Baseline", "Improved") if en else ("基准车", "改进车")
    scenario_label = "Scenario" if en else "场景"
    emissions_label = "Cumulative kg CO2e / vehicle" if en else "累计排放 kg CO2e / 辆"
    distance_label = "Distance" if en else "里程"
    max_emission = max(0, max(max(p["baseline_kg"], p["improved_kg"]) for p in result["points"])) * 1.12 or 1
    min_emission = min(0, min(min(p["baseline_kg"], p["improved_kg"]) for p in result["points"])) * 1.12
    def x(km):
        return left + km / max_km * plot_w
    def y(kg):
        return height - bottom - (kg - min_emission) / (max_emission - min_emission) * plot_h
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">Vehicle carbon crossover</title>',
        f'<desc id="desc">{escape(result["scenario_id"])}. Net abatement {result["net_abatement_kg"]:.2f} kg CO2e per vehicle. Equality points and intervals shown within observation horizon.</desc>',
        '<rect width="100%" height="100%" fill="#f7f6f0"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" fill="#152f31">',
        f'<text x="45" y="43" font-size="25" font-weight="700">{heading}</text>',
        f'<text x="45" y="70" font-size="14">{scenario_label}: {escape(result["scenario_id"])}</text>',
        f'<text x="45" y="94" font-size="13">{baseline_label}: {escape(result["input"]["baseline"]["name"])}</text>',
        f'<text x="480" y="94" font-size="13">{improved_label}: {escape(result["input"]["improved"]["name"])}</text>',
    ]
    for tick in range(6):
        value = min_emission + (max_emission - min_emission) * tick / 5
        py = y(value)
        elements.extend([
            f'<line x1="{left}" y1="{py:.2f}" x2="{width-right}" y2="{py:.2f}" stroke="#d9dfd9"/>',
            f'<text x="{left-12}" y="{py+5:.2f}" text-anchor="end" font-size="12">{value:,.0f}</text>',
            f'<text x="{x(max_km*tick/5):.2f}" y="{height-bottom+25}" text-anchor="middle" font-size="12">{max_km*tick/5/distance_scale:,.0f}</text>',
        ])
    for interval in result["equality_intervals_km"]:
        elements.append(f'<rect x="{x(interval["start_km"]):.2f}" y="{top}" width="{x(interval["end_km"])-x(interval["start_km"]):.2f}" height="{plot_h}" fill="#e2a442" opacity=".14"/>')
    for key, color in (("baseline_kg", "#6b7783"), ("improved_kg", "#087e79")):
        coords = " ".join(f'{x(p["distance_km"]):.2f},{y(p[key]):.2f}' for p in result["points"])
        elements.append(f'<polyline points="{coords}" stroke="{color}" stroke-width="3" fill="none"/>')
    for km in result["equality_points_km"]:
        kg = next((p["baseline_kg"] for p in reversed(result["points"]) if p["distance_km"] == km), None)
        if kg is None:
            for segment in result["segments"]:
                if segment["start_km"] - 1e-8 <= km <= segment["end_km"] + 1e-8:
                    kg = (segment["baseline_start_kg"] + (km - segment["start_km"]) * segment["baseline_kg_per_km"]
                          if "baseline_start_kg" in segment else segment["baseline_total_kg"] - (segment["end_km"] - km) * segment["baseline_kg_per_km"])
                    break
        elements.extend([
            f'<line x1="{x(km):.2f}" y1="{top}" x2="{x(km):.2f}" y2="{height-bottom}" stroke="#bc7332" stroke-dasharray="5 5"/>',
            f'<circle cx="{x(km):.2f}" cy="{y(kg):.2f}" r="5" fill="#bc7332"/>',
            f'<text x="{x(km)+8:.2f}" y="{top+18}" fill="#8a4a18" font-size="12">{km/distance_scale:,.0f} {display_unit}</text>',
        ])
    elements.extend([
        f'<line x1="{left}" y1="{height-bottom}" x2="{width-right}" y2="{height-bottom}" stroke="#152f31"/>',
        f'<text x="{left}" y="{top-12}" font-size="12">{emissions_label}</text>',
        f'<text x="{width-right}" y="{height-bottom+46}" text-anchor="end" font-size="12">{distance_label} ({display_unit})</text>',
        f'<text x="45" y="{height-bottom+67}" font-size="15" font-weight="600">{("At" if en else "在")} {max_km/distance_scale:,.0f} {display_unit}: {result["net_abatement_kg"]:,.2f} kg CO2e {("net abatement / vehicle" if en else "净减排 / 辆")}</text>',
        f'<line x1="630" y1="565" x2="660" y2="565" stroke="#6b7783" stroke-width="3"/><text x="669" y="570" font-size="12">{baseline_label}</text>',
        f'<line x1="780" y1="565" x2="810" y2="565" stroke="#087e79" stroke-width="3"/><text x="819" y="570" font-size="12">{improved_label}</text>',
    ])
    for index, line in enumerate(footer_lines):
        elements.append(f'<text x="45" y="{615 + index * 19}" font-size="11">{escape(line)}</text>')
    elements.append('</g></svg>')
    return "\n".join(elements) + "\n"
