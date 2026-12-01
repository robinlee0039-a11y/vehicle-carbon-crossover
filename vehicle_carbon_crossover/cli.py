"""Offline command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .export import fleet_measure, write_fleet_csv, write_report
from .model import ScenarioError, analyze, number, validate


def _energy_assignment(text: str) -> tuple[str, float]:
    try:
        key, value = text.split("=", 1)
        if not key:
            raise ValueError()
        return key, number(float(value), text)
    except (ValueError, ScenarioError) as exc:
        raise ScenarioError(f"{text}: expected ENERGY=NONNEGATIVE_NUMBER") from exc


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Compare vehicle manufacturing and use-phase carbon over common mileage.")
    p.add_argument("scenario", type=Path, help="UTF-8 scenario JSON")
    p.add_argument("--out", type=Path, default=Path("results"), help="Report directory (default: results)")
    p.add_argument("--horizon-km", type=float, help="Truncate the input horizon; no extrapolation")
    p.add_argument("--improved-energy", action="append", default=[], metavar="ENERGY=VALUE", help="Override improved consumption /100km; repeatable")
    p.add_argument("--savings-percent", type=float, help="Set improved consumption to baseline*(1-percent/100)")
    p.add_argument("--savings-energy", default="gasoline", help="Energy for --savings-percent (default: gasoline)")
    p.add_argument("--factor", action="append", default=[], metavar="STAGE:ENERGY=VALUE", help="Override a shared factor, zero-based stage index; metadata and unit preserved")
    p.add_argument("--vehicle-count", type=int, help="Whole-fleet applicable vehicle count")
    p.add_argument("--evaluation-years", type=float, help="Evaluation period metadata")
    p.add_argument("--fleet-csv", type=Path, help="Export one whole-fleet measure for abatement-budget")
    p.add_argument("--upfront-cost", type=float, help="Whole-measure upfront cost in input currency")
    p.add_argument("--net-cost", type=float, help="Whole-measure life-cycle net cost including upfront cost; savings negative")
    p.add_argument("--measure-id", help="Measure ID (default: scenario_id)")
    p.add_argument("--group", default="vehicle-retrofit", help="Mutually exclusive measure group")
    return p


def main(argv: list[str] | None = None) -> int:
    # Windows redirected streams may inherit cp1252 or another legacy encoding.
    # Keep machine-readable reports and contextual errors consistently UTF-8.
    # Test/caller streams such as StringIO have no reconfigure method.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")
    p = parser()
    args = p.parse_args(argv)
    try:
        data = json.loads(args.scenario.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ScenarioError("scenario: expected an object")
        data = validate(data)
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
            factor["source"] = f"User override; original source: {factor.get('source', '')}"
        if args.vehicle_count is not None:
            data["vehicle_count"] = args.vehicle_count
        if args.evaluation_years is not None:
            data["evaluation_years"] = args.evaluation_years
        result = analyze(data, horizon_km=args.horizon_km)
        measure = None
        if args.fleet_csv:
            if args.upfront_cost is None or args.net_cost is None:
                raise ScenarioError("--fleet-csv requires --upfront-cost and --net-cost (whole-measure amounts)")
            measure = fleet_measure(result, upfront_cost=args.upfront_cost, net_cost=args.net_cost,
                                    measure_id=args.measure_id, group=args.group)
        write_report(result, args.out)
        if measure:
            write_fleet_csv(measure, args.fleet_csv)
        overview = {k: result[k] for k in ("scenario_id", "status", "horizon_km", "equality_points_km", "equality_intervals_km", "sustained_breakeven_km", "baseline_total_kg", "improved_total_kg", "net_abatement_kg", "units")}
        print(json.dumps(overview, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ScenarioError, OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
