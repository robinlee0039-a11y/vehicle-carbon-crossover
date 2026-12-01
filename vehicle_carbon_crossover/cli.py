"""Offline command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .export import fleet_measure, write_fleet_csv, write_report
from .model import ScenarioError, analyze, number, validate
from .us_units import KM_PER_MILE, LITERS_PER_US_GALLON, consumption_to_metric


def _energy_assignment(text: str) -> tuple[str, float]:
    try:
        key, value = text.split("=", 1)
        if not key:
            raise ValueError()
        return key, number(float(value), text)
    except (ValueError, ScenarioError) as exc:
        raise ScenarioError(f"{text}: expected ENERGY=NONNEGATIVE_NUMBER") from exc


def parser(lang: str = "zh") -> argparse.ArgumentParser:
    def t(en, zh):
        return en if lang == "en" else zh
    p = argparse.ArgumentParser(description=t("Compare vehicle manufacturing and use-phase carbon over common mileage.", "比较相同里程下的车辆制造与使用排放。"))
    p.add_argument("scenario", type=Path, help=t("UTF-8 metric or US scenario JSON", "UTF-8 场景 JSON，支持公制和美制"))
    p.add_argument("--lang", choices=("en", "zh"), default="zh", help=t("Report and help language (default: zh)", "报告和帮助语言，默认 zh"))
    p.add_argument("--units", choices=("us", "metric"), default="metric", help=t("Display miles or kilometers; canonical output remains SI", "显示英里或公里；规范输出仍为公制"))
    p.add_argument("--out", type=Path, default=Path("results"), help=t("Report directory (default: results)", "报告目录，默认 results"))
    horizons = p.add_mutually_exclusive_group()
    horizons.add_argument("--horizon-km", type=float, help=t("Truncate horizon in kilometers; no extrapolation", "截短观察期，单位公里，不外推"))
    horizons.add_argument("--horizon-mi", type=float, help=t("Truncate horizon in miles; no extrapolation", "截短观察期，单位英里，不外推"))
    p.add_argument("--improved-energy", action="append", default=[], metavar="ENERGY=VALUE", help=t("Override improved consumption per100mi for US input, per100km otherwise", "覆盖改进车能耗：美制输入为每100英里，否则每100公里"))
    p.add_argument("--savings-percent", type=float, help=t("Set improved consumption to baseline*(1-percent/100)", "按基准能耗设置节能百分比"))
    p.add_argument("--savings-energy", default="gasoline", help=t("Energy for savings-percent (default: gasoline)", "节能百分比对应能源，默认 gasoline"))
    p.add_argument("--factor", action="append", default=[], metavar="STAGE:ENERGY=VALUE", help=t("Override shared factor in original input units; stage index starts at zero", "覆盖共享因子，沿用原始输入单位；阶段从0起"))
    p.add_argument("--vehicle-count", type=int, help=t("Whole-fleet applicable vehicle count", "适用车辆数"))
    p.add_argument("--evaluation-years", type=float, help=t("Evaluation period in years", "评价期年数"))
    p.add_argument("--fleet-csv", type=Path, help=t("Export whole-fleet measure in metric t CO2e", "导出整项车队措施，排放量恒为公吨 CO2e"))
    p.add_argument("--upfront-cost", type=float, help=t("Whole-measure upfront cost in input currency", "输入币种下整项前期成本"))
    p.add_argument("--net-cost", type=float, help=t("Whole-measure net cost including upfront cost; savings negative", "整项全周期净成本，含前期投入；节省为负"))
    p.add_argument("--measure-id", help=t("Measure ID (default: scenario_id)", "措施 ID，默认场景 ID"))
    p.add_argument("--group", default="vehicle-retrofit", help=t("Mutually exclusive measure group", "互斥组名称"))
    return p


def main(argv: list[str] | None = None) -> int:
    # Windows redirected streams may inherit cp1252 or another legacy encoding.
    # Keep machine-readable reports and contextual errors consistently UTF-8.
    # Test/caller streams such as StringIO have no reconfigure method.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")
    language_parser = argparse.ArgumentParser(add_help=False)
    language_parser.add_argument("--lang", choices=("en", "zh"), default="zh")
    language, _ = language_parser.parse_known_args(argv)
    p = parser(language.lang)
    args = p.parse_args(argv)
    try:
        data = json.loads(args.scenario.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ScenarioError("scenario: expected an object")
        original_us = data.get("input_units") == "us"
        data = validate(data)
        original_energy_units = {fuel: unit for side in ("baseline", "improved") for fuel, unit in data["original_input"][side]["energy_units"].items()} if original_us else {}
        if args.savings_percent is not None:
            pct = number(args.savings_percent, "savings_percent")
            if pct > 100:
                raise ScenarioError("savings_percent: expected 0..100")
            if args.savings_energy not in data.get("baseline", {}).get("energy_per_100km", {}):
                raise ScenarioError(f"baseline.energy_per_100km.{args.savings_energy}: unknown energy")
            if any("improved_energy_per_100km" in s for s in data.get("stages", [])):
                raise ScenarioError("savings_percent cannot override stage-specific improved energy; edit the stages explicitly")
            data["improved"]["energy_per_100km"][args.savings_energy] = data["baseline"]["energy_per_100km"][args.savings_energy] * (1 - pct / 100)
        for value in args.improved_energy:
            key, amount = _energy_assignment(value)
            if original_us:
                if key not in original_energy_units:
                    raise ScenarioError(f"--improved-energy {key}: energy not declared in US input")
                amount = consumption_to_metric(amount, original_energy_units[key])
            if any("improved_energy_per_100km" in s for s in data.get("stages", [])):
                raise ScenarioError("improved-energy cannot override stage-specific improved energy; edit the stages explicitly")
            data.setdefault("improved", {}).setdefault("energy_per_100km", {})[key] = amount
        for assignment in args.factor:
            try:
                stage_text, energy_text = assignment.split(":", 1)
                index = int(stage_text)
                fuel, value = _energy_assignment(energy_text)
                if index < 0:
                    raise ValueError()
                factor = data["stages"][index]["factors"][fuel]
            except (ValueError, IndexError, KeyError, TypeError) as exc:
                raise ScenarioError(f"--factor {assignment}: expected existing zero-based STAGE:ENERGY=VALUE") from exc
            factor["value"] = value
            if original_us and original_energy_units.get(fuel) == "USgal":
                factor["value"] /= LITERS_PER_US_GALLON
            factor["source"] = f"User override; original source: {factor.get('source', '')}"
            factor["kind"] = "user"
        if args.vehicle_count is not None:
            data["vehicle_count"] = args.vehicle_count
        if args.evaluation_years is not None:
            data["evaluation_years"] = args.evaluation_years
        horizon = args.horizon_mi * KM_PER_MILE if args.horizon_mi is not None else args.horizon_km
        result = analyze(data, horizon_km=horizon, lang=args.lang, units=args.units)
        measure = None
        if args.fleet_csv:
            if args.upfront_cost is None or args.net_cost is None:
                raise ScenarioError("--fleet-csv requires --upfront-cost and --net-cost (whole-measure amounts)")
            measure = fleet_measure(result, upfront_cost=args.upfront_cost, net_cost=args.net_cost,
                                    measure_id=args.measure_id, group=args.group)
        write_report(result, args.out)
        if measure:
            write_fleet_csv(measure, args.fleet_csv)
        overview = {k: result[k] for k in ("scenario_id", "status", "language", "display", "horizon_km", "equality_points_km", "equality_intervals_km", "sustained_breakeven_km", "baseline_total_kg", "improved_total_kg", "net_abatement_kg", "units")}
        for key in ("lifecycle_metadata", "lifecycle_breakdown_kg", "jump_crossovers"):
            if key in result:
                overview[key] = result[key]
        print(json.dumps(overview, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ScenarioError, OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(f"{'Input error' if args.lang == 'en' else '输入错误'}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
