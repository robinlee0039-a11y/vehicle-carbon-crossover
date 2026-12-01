import copy
import csv
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from vehicle_carbon_crossover import ScenarioError, analyze, normalize_us_scenario
from vehicle_carbon_crossover.export import fleet_measure, svg_chart, write_fleet_csv
from vehicle_carbon_crossover.us_units import (
    KM_PER_MILE, LITERS_PER_US_GALLON, METRIC_TONNES_PER_SHORT_TON,
    consumption_to_metric, consumption_to_us,
)

ROOT = Path(__file__).resolve().parents[1]


def us_example(name="bev"):
    return json.loads((ROOT / "examples" / "us" / f"ice-vs-{name}.json").read_text(encoding="utf-8"))


class USUnitsTests(unittest.TestCase):
    def test_exact_definitions_and_consumption_round_trip(self):
        self.assertEqual(KM_PER_MILE, 1.609344)
        self.assertEqual(LITERS_PER_US_GALLON, 3.785411784)
        self.assertEqual(METRIC_TONNES_PER_SHORT_TON, 0.90718474)
        self.assertAlmostEqual(consumption_to_metric(100 / 30, "USgal"), 7.840486111111111)
        self.assertAlmostEqual(consumption_to_us(consumption_to_metric(100 / 30, "USgal"), "L"), 100 / 30)
        self.assertAlmostEqual(consumption_to_us(consumption_to_metric(30, "kWh"), "kWh"), 30)

    def test_us_physical_answer_and_mile_crossover(self):
        result = analyze(us_example(), lang="en", units="us")
        # 100,000 mi /30 mpg *11 kg/USgal +6,000 kg =42,666.6667.
        # BEV: 50,000mi*30/100*(.4+.3) +10,000kg =20,500kg.
        self.assertAlmostEqual(result["baseline_total_kg"], 42666.66666666667)
        self.assertAlmostEqual(result["improved_total_kg"], 20500)
        self.assertAlmostEqual(result["net_abatement_kg"], 22166.66666666667)
        self.assertAlmostEqual(result["display"]["horizon_distance"], 100000)
        self.assertAlmostEqual(result["display"]["sustained_breakeven_distance"], 16216.216216216217)
        self.assertAlmostEqual(result["horizon_km"], 160934.4)
        self.assertEqual(result["units"]["distance"], "km")
        self.assertEqual(result["status"], "Break-even reached within horizon")

    def test_normalization_preserves_original_and_is_idempotent(self):
        original = us_example()
        saved = copy.deepcopy(original)
        normalized = normalize_us_scenario(original)
        self.assertEqual(original, saved)
        self.assertEqual(normalized["original_input"], original)
        self.assertEqual(normalize_us_scenario(normalized), normalized)
        self.assertEqual(normalized["baseline"]["energy_units"]["gasoline"], "L")
        self.assertAlmostEqual(normalized["stages"][0]["factors"]["gasoline"]["value"], 11 / 3.785411784)
        self.assertAlmostEqual(analyze(normalized)["net_abatement_kg"], analyze(original)["net_abatement_kg"])

    def test_all_us_powertrains_and_metric_fleet_tonnes(self):
        expected = {"bev": 22166.66666666667, "hev": 11222.222222222223, "phev": 14816.66666666667}
        for powertrain, kg in expected.items():
            with self.subTest(powertrain=powertrain):
                result = analyze(us_example(powertrain), lang="en", units="us")
                self.assertAlmostEqual(result["net_abatement_kg"], kg)
                measure = fleet_measure(result, upfront_cost=10000, net_cost=-5000)
                self.assertAlmostEqual(measure["abatement_t"], kg / 1000 * 10)
                self.assertEqual((measure["currency"], measure["currency_year"], measure["evaluation_years"]), ("USD", 2024, 5))

    def test_stage_us_consumption_and_factor_overrides(self):
        data = us_example("phev")
        data["stages"][0]["improved_energy_per_100mi"] = {"gasoline": 1, "electricity": 10}
        data["stages"][0]["improved_factors"] = {"gasoline": copy.deepcopy(data["stages"][0]["factors"]["gasoline"])}
        data["stages"][0]["improved_factors"]["gasoline"]["value"] = 12
        result = analyze(data)
        self.assertAlmostEqual(result["segments"][0]["improved_use_kg"], 8000)

    def test_us_rejects_ambiguous_gallons_and_mixed_fields(self):
        data = us_example()
        data["baseline"]["energy_units"]["gasoline"] = "gal"
        with self.assertRaisesRegex(ScenarioError, "USgal"):
            analyze(data)
        data = us_example()
        data["stages"][0]["distance_km"] = 100
        with self.assertRaisesRegex(ScenarioError, "distance_mi"):
            analyze(data)

    def test_us_api_shared_vehicles_stages_and_factors_match_json_inputs(self):
        variants = []
        data = us_example()
        data["improved"] = data["baseline"]
        variants.append(data)
        data = us_example()
        data["stages"] = [data["stages"][0]] * 2
        variants.append(data)
        data = us_example()
        data["stages"][0]["baseline_factors"] = {"gasoline": data["stages"][0]["factors"]["gasoline"]}
        variants.append(data)
        for index, data in enumerate(variants):
            with self.subTest(alias=index):
                # JSON serialization removes object aliases; semantics must match.
                expected = analyze(json.loads(json.dumps(data)))
                actual = analyze(data)
                self.assertAlmostEqual(actual["net_abatement_kg"], expected["net_abatement_kg"])
                self.assertEqual(actual["equality_intervals_km"], expected["equality_intervals_km"])

    def test_us_fleet_csv_rounding_matches_optimizer_precision(self):
        measure = fleet_measure(analyze(us_example()), upfront_cost=10000.123456789, net_cost=-5000.123456789)
        original_tonnes = Decimal(str(measure["abatement_t"]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fleet.csv"
            write_fleet_csv(measure, path)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
            for key in ("upfront_cost", "net_cost", "abatement_t"):
                self.assertGreaterEqual(Decimal(row[key]).as_tuple().exponent, -8)
            self.assertLessEqual(abs(Decimal(row["abatement_t"]) - original_tonnes), Decimal("0.000000005"))
            self.assertEqual(row["currency"], "USD")
        self.assertEqual(Decimal(str(measure["abatement_t"])), original_tonnes)

    def test_english_miles_chart_and_metric_input_display(self):
        result = analyze(us_example(), lang="en", units="us")
        chart = svg_chart(result)
        self.assertIn("Distance (mi)", chart)
        self.assertIn("16,216 mi", chart)
        metric = normalize_us_scenario(us_example())
        metric_result = analyze(metric, lang="en", units="us")
        self.assertAlmostEqual(metric_result["display"]["horizon_distance"], 100000)

    def test_english_help_and_us_cli_overrides(self):
        help_run = subprocess.run([sys.executable, "-m", "vehicle_carbon_crossover", "--lang", "en", "--help"], capture_output=True)
        self.assertEqual(help_run.returncode, 0)
        self.assertIn("US scenario JSON", help_run.stdout.decode("utf-8"))
        with tempfile.TemporaryDirectory() as folder:
            run = subprocess.run([sys.executable, "-m", "vehicle_carbon_crossover", str(ROOT / "examples/us/ice-vs-bev.json"), "--lang", "en", "--units", "us", "--horizon-mi", "10000", "--improved-energy", "electricity=20", "--factor", "0:gasoline=12", "--out", folder], capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8"))
            report = json.loads(run.stdout)
            self.assertAlmostEqual(report["display"]["horizon_distance"], 10000)
            # ICE: 6,000+10,000/30*12=10,000; BEV:10,000+100*20*.4=10,800.
            self.assertAlmostEqual(report["net_abatement_kg"], -800)
            self.assertEqual(report["status"], "No equality within horizon")


if __name__ == "__main__":
    unittest.main()
