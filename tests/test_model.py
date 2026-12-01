import copy
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vehicle_carbon_crossover import ScenarioError, analyze
from vehicle_carbon_crossover.export import fleet_measure, write_fleet_csv, write_report

ROOT = Path(__file__).resolve().parents[1]


def example():
    return json.loads((ROOT / "examples" / "lightweight.json").read_text(encoding="utf-8"))


def factor(value, unit="L"):
    return {"value": value, "unit": f"kg CO2e/{unit}", "source": "Synthetic test", "year": 2025,
            "region": "CN", "boundary": "use-phase"}


class ModelTests(unittest.TestCase):
    def test_acceptance(self):
        result = analyze(example())
        self.assertEqual(result["equality_points_km"], [24000])
        self.assertEqual(result["sustained_breakeven_km"], 24000)
        self.assertAlmostEqual(result["baseline_total_kg"], 15750)
        self.assertAlmostEqual(result["improved_total_kg"], 14850)
        self.assertAlmostEqual(result["net_abatement_kg"], 900)
        self.assertEqual(result["units"]["net_abatement"], "kg CO2e/vehicle")

    def test_less_savings_and_truncated_horizon(self):
        data = example()
        data["improved"]["energy_per_100km"]["gasoline"] = 6
        self.assertAlmostEqual(analyze(data)["equality_points_km"][0], 48000)
        result = analyze(data, horizon_km=20000)
        self.assertEqual(result["status"], "期内未持平")
        self.assertIsNone(result["sustained_breakeven_km"])
        self.assertAlmostEqual(result["net_abatement_kg"], -350)

    def test_initially_better(self):
        data = example()
        data["improved"]["manufacturing_kg"] = 5500
        result = analyze(data)
        self.assertEqual(result["sustained_breakeven_km"], 0)
        self.assertEqual(result["equality_points_km"], [])

    def test_all_equal(self):
        data = example()
        data["improved"] = copy.deepcopy(data["baseline"])
        data["stages"] *= 2
        result = analyze(data)
        self.assertEqual(result["equality_intervals_km"], [{"start_km": 0, "end_km": 120000}])
        self.assertEqual(result["equality_points_km"], [])
        self.assertEqual(result["sustained_breakeven_km"], 0)

    def test_three_crossings(self):
        data = example()
        data["baseline"].update(manufacturing_kg=0, energy_per_100km={"gasoline": 10})
        data["improved"].update(manufacturing_kg=100, energy_per_100km={"electricity": 10}, energy_units={"electricity": "kWh"})
        data["stages"] = [{"distance_km": 1000, "factors": {"gasoline": factor(g), "electricity": factor(e, "kWh")}}
                          for g, e in [(3, 1), (1, 3), (3, 1)]]
        result = analyze(data)
        self.assertEqual(result["equality_points_km"], [500, 1500, 2500])
        self.assertEqual(result["sustained_breakeven_km"], 2500)
        self.assertEqual(result["net_abatement_kg"], 100)

    def test_equal_interval_with_isolated_point(self):
        data = example()
        data["baseline"]["manufacturing_kg"] = 0
        data["improved"]["manufacturing_kg"] = 100
        data["baseline"]["energy_per_100km"]["gasoline"] = 10
        data["improved"]["energy_per_100km"]["gasoline"] = 0
        data["stages"] = [
            {"distance_km": 100, "factors": {"gasoline": factor(10)}},
            {"distance_km": 100, "factors": {"gasoline": factor(0)}},
            {"distance_km": 100, "factors": {"gasoline": factor(10)}},
        ]
        result = analyze(data)
        self.assertEqual(result["equality_intervals_km"], [{"start_km": 100, "end_km": 200}])
        self.assertEqual(result["equality_points_km"], [])
        self.assertEqual(result["sustained_breakeven_km"], 100)

    def test_endpoint_break_even(self):
        result = analyze(example(), horizon_km=24000)
        self.assertEqual(result["equality_points_km"], [24000])
        self.assertEqual(result["sustained_breakeven_km"], 24000)

    def test_initial_equality_then_worse(self):
        data = example()
        data["improved"]["manufacturing_kg"] = 6000
        data["improved"]["energy_per_100km"]["gasoline"] = 7
        result = analyze(data)
        self.assertEqual(result["equality_points_km"], [0])
        self.assertIsNone(result["sustained_breakeven_km"])

    def test_missing_factor_error_locates_stage_and_fuel(self):
        data = example()
        data["stages"][0]["factors"] = {}
        with self.assertRaisesRegex(ScenarioError, r"stages\[0\].factors.gasoline"):
            analyze(data)

    def test_unit_boundary_and_nonfinite_validation(self):
        for field, value, error in [("unit", "kg CO2e/kWh", "unit"), ("unit", 5, "unit"), ("year", True, "year"), ("value", float("nan"), "finite")]:
            data = example()
            data["stages"][0]["factors"]["gasoline"][field] = value
            with self.assertRaisesRegex(ScenarioError, error):
                analyze(data)
        data = example()
        data["stages"].append(copy.deepcopy(data["stages"][0]))
        data["stages"][1]["factors"]["gasoline"]["boundary"] = "tailpipe-only"
        with self.assertRaisesRegex(ScenarioError, "boundary"):
            analyze(data)

    def test_zero_consumption_needs_no_factor(self):
        data = example()
        data["baseline"]["energy_per_100km"]["hydrogen"] = 0
        data["baseline"]["energy_units"]["hydrogen"] = "kg"
        self.assertEqual(analyze(data)["net_abatement_kg"], 900)

    def test_stage_energy_and_per_vehicle_factor(self):
        data = example()
        data["stages"][0]["improved_energy_per_100km"] = {"gasoline": 6}
        data["stages"][0]["improved_factors"] = {"gasoline": factor(2)}
        result = analyze(data)
        self.assertAlmostEqual(result["improved_total_kg"], 13800)
        self.assertAlmostEqual(result["net_abatement_kg"], 1950)

    def test_stage_only_energy_uses_declared_units(self):
        data = example()
        for side in ("baseline", "improved"):
            data[side]["energy_units"]["electricity"] = "kWh"
        data["stages"][0].update(
            baseline_energy_per_100km={"electricity": 15},
            improved_energy_per_100km={"electricity": 12},
            factors={"electricity": factor(0.55, "kWh")},
        )
        result = analyze(data)
        self.assertAlmostEqual(result["segments"][0]["baseline_kg_per_km"], 0.0825)
        self.assertAlmostEqual(result["segments"][0]["improved_kg_per_km"], 0.066)
        self.assertAlmostEqual(result["net_abatement_kg"], 390)
        self.assertAlmostEqual(result["sustained_breakeven_km"], 600 / 0.0165)
        data["improved"]["energy_units"]["electricity"] = "MWh"
        with self.assertRaisesRegex(ScenarioError, "improved.energy_units.electricity"):
            analyze(data)

    def test_input_not_mutated(self):
        data = example()
        original = copy.deepcopy(data)
        result = analyze(data)
        result["input"]["baseline"]["name"] = "changed"
        self.assertEqual(data, original)

    def test_fleet_conversion_and_exports(self):
        result = analyze(example())
        measure = fleet_measure(result, upfront_cost=7000, net_cost=2800)
        self.assertEqual(measure["abatement_t"], 9)
        self.assertEqual(measure["scenario_id"], result["scenario_id"])
        with tempfile.TemporaryDirectory() as folder:
            write_report(result, folder)
            write_fleet_csv(measure, Path(folder) / "fleet.csv")
            self.assertEqual(json.loads((Path(folder) / "summary.json").read_text(encoding="utf-8"))["net_abatement_kg"], 900)
            with (Path(folder) / "fleet.csv").open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(float(next(csv.DictReader(stream))["abatement_t"]), 9)
            self.assertIn("24,000 km", (Path(folder) / "crossover.svg").read_text(encoding="utf-8"))

    def test_negative_abatement_export_rejected(self):
        with self.assertRaisesRegex(ScenarioError, "negative net abatement"):
            fleet_measure(analyze(example(), horizon_km=1000), upfront_cost=1, net_cost=-1)

    def test_all_powertrain_examples(self):
        # ICE total=22,250; BEV=16,125; PHEV=17,550; HEV=19,500 kg/vehicle.
        for name, expected in [("fuel-vs-bev.json", 6125), ("fuel-vs-hybrid.json", 4700), ("fuel-vs-hev.json", 2750)]:
            data = json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))
            with self.subTest(name=name):
                result = analyze(data)
                self.assertAlmostEqual(result["net_abatement_kg"], expected)
                self.assertEqual(result["horizon_km"], 100000)

    def test_phev_combines_fuel_and_grid_energy_in_each_stage(self):
        data = json.loads((ROOT / "examples" / "fuel-vs-hybrid.json").read_text(encoding="utf-8"))
        result = analyze(data)
        # PHEV: 2.5 L/100km*2.5 + 8 kWh/100km*0.55 = 10.65kg/100km.
        self.assertAlmostEqual(result["segments"][0]["improved_kg_per_km"], 0.1065)
        self.assertAlmostEqual(result["segments"][1]["improved_kg_per_km"], 0.0945)
        # Compare PHEV and BEV directly, including different manufacturing burdens.
        bev = json.loads((ROOT / "examples" / "fuel-vs-bev.json").read_text(encoding="utf-8"))
        data["baseline"] = copy.deepcopy(data["improved"])
        data["improved"] = bev["improved"]
        compared = analyze(data)
        self.assertAlmostEqual(compared["net_abatement_kg"], 1425)

    def test_currency_year_preserved(self):
        data = example()
        data["currency_year"] = 2025
        result = analyze(data)
        self.assertEqual(fleet_measure(result, upfront_cost=1, net_cost=1)["currency_year"], 2025)

    def test_cli_error_and_override(self):
        with tempfile.TemporaryDirectory() as folder:
            run = subprocess.run([sys.executable, "-m", "vehicle_carbon_crossover", str(ROOT / "examples" / "lightweight.json"), "--out", folder,
                                  "--improved-energy", "gasoline=6", "--horizon-km", "20000"], text=True, capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["status"], "期内未持平")
            run = subprocess.run([sys.executable, "-m", "vehicle_carbon_crossover", str(ROOT / "examples" / "lightweight.json"), "--factor", "9:gasoline=3"], text=True, capture_output=True)
            self.assertEqual(run.returncode, 2)
            self.assertIn("--factor", run.stderr)

    def test_cli_uses_utf8_when_redirected_with_legacy_windows_encoding(self):
        env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
        with tempfile.TemporaryDirectory() as folder:
            run = subprocess.run(
                [sys.executable, "-m", "vehicle_carbon_crossover", str(ROOT / "examples" / "lightweight.json"), "--out", folder],
                capture_output=True, env=env,
            )
            self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8"))
            self.assertEqual(json.loads(run.stdout.decode("utf-8"))["status"], "期内已持平")
            missing = Path(folder) / "不存在.json"
            error = subprocess.run(
                [sys.executable, "-m", "vehicle_carbon_crossover", str(missing)],
                capture_output=True, env=env,
            )
            self.assertEqual(error.returncode, 2)
            self.assertIn("不存在.json", error.stderr.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
