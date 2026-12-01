import copy
import csv
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from vehicle_carbon_crossover import ScenarioError, analyze
from vehicle_carbon_crossover.export import fleet_measure, svg_chart, write_fleet_csv
from vehicle_carbon_crossover.us_units import KM_PER_MILE, LITERS_PER_US_GALLON

ROOT = Path(__file__).resolve().parents[1]


def hand():
    return json.loads((ROOT / "examples/lifecycle/hand-calculation.json").read_text(encoding="utf-8"))


def sourced(value):
    return {"value": value, "source": "Synthetic hand-calculation assumption", "kind": "synthetic", "year": 2024, "region": "US"}


def split(data):
    data = copy.deepcopy(data)
    for side in ("baseline", "improved"):
        data[side]["lifecycle"]["energy_factor_scope"] = "split"
    for energy, direct, upstream in (("gasoline", 2, 1), ("electricity", 0, .4)):
        factor = data["stages"][0]["factors"][energy]
        factor.update(value=direct, upstream_value=upstream, upstream_source="Synthetic upstream assumption", boundary="split operation plus upstream")
    return data


def native_us(data):
    data = copy.deepcopy(data)
    data["input_units"] = "us"
    for side in ("baseline", "improved"):
        vehicle = data[side]
        vehicle["energy_per_100mi"] = {
            energy: value * KM_PER_MILE / (LITERS_PER_US_GALLON if vehicle["energy_units"][energy] == "L" else 1)
            for energy, value in vehicle.pop("energy_per_100km").items()}
        vehicle["energy_units"] = {energy: "USgal" if unit == "L" else unit for energy, unit in vehicle["energy_units"].items()}
    for stage in data["stages"]:
        stage["distance_mi"] = stage.pop("distance_km") / KM_PER_MILE
        gas = stage["factors"]["gasoline"]
        gas["value"] *= LITERS_PER_US_GALLON
        if "upstream_value" in gas:
            gas["upstream_value"] *= LITERS_PER_US_GALLON
        gas["unit"] = "kg CO2e/USgal"
    return data


def simple(baseline=100, improved=200):
    data = hand()
    data["stages"] = [{"distance_km": 10000, "factors": {}}]
    for side, amount in (("baseline", baseline), ("improved", improved)):
        vehicle = data[side]
        vehicle["manufacturing_kg"] = amount
        vehicle["energy_per_100km"] = {"gasoline": 0}
        vehicle["energy_units"] = {"gasoline": "L"}
        inventory = vehicle["lifecycle"]
        inventory["production"] = {"materials_kg": sourced(amount), "assembly_kg": sourced(0), "battery_kg": sourced(0)}
        inventory["distribution_kg"] = sourced(0)
        inventory["maintenance_kg_per_km"] = sourced(0)
        inventory["replacement_events"] = []
        inventory["end_of_life"] = {"processing_kg": sourced(0), "recycling_credit_kg": sourced(0), "allocation_method": "cutoff"}
    return data


def event(kg, distance=5000):
    return {"id": "battery-1", "distance_km": distance, "category": "battery_replacement", "emissions_kg": sourced(kg)}


class LifecycleTests(unittest.TestCase):
    def test_hand_calculation_all_parts_and_no_manufacturing_double_count(self):
        result = analyze(hand(), lang="en")
        self.assertEqual((result["baseline_total_kg"], result["improved_total_kg"], result["net_abatement_kg"]), (3430, 3170, 260))
        base = result["lifecycle_breakdown_kg"]["baseline"]
        self.assertEqual((base["materials"], base["assembly"], base["initial_battery"]), (1000, 500, 100))
        self.assertEqual((base["distribution"], base["energy_total"], base["maintenance"], base["replacements"]), (50, 1500, 100, 100))
        self.assertEqual((base["end_of_life_processing"], base["recycling_credit"], base["total"]), (100, -20, 3430))
        self.assertIsNone(base["energy_operation"])
        self.assertEqual(result["points"][0]["baseline_kg"], 1650)
        self.assertAlmostEqual(result["equality_points_km"][0], 220 / .072)
        self.assertAlmostEqual(result["equality_points_km"][1], 5000 + 260 / .072)
        self.assertAlmostEqual(result["sustained_breakeven_km"], 5000 + 260 / .072)
        self.assertEqual(result["jump_crossovers"][0]["distance_km"], 5000)
        self.assertEqual(result["jump_crossovers"][0]["net_abatement_before_kg"], 240)
        self.assertEqual(result["jump_crossovers"][0]["net_abatement_after_kg"], -260)

    def test_split_and_bundled_wtw_are_physically_equivalent(self):
        bundled = analyze(hand())
        detailed = analyze(split(hand()))
        for key in ("baseline_total_kg", "improved_total_kg", "net_abatement_kg", "sustained_breakeven_km"):
            self.assertAlmostEqual(bundled[key], detailed[key])
        base = detailed["lifecycle_breakdown_kg"]["baseline"]
        self.assertAlmostEqual(base["energy_operation"], 1000)
        self.assertAlmostEqual(base["energy_upstream"], 500)
        self.assertAlmostEqual(base["energy_total"], 1500)
        improved = detailed["lifecycle_breakdown_kg"]["improved"]
        self.assertEqual((improved["energy_operation"], improved["energy_upstream"]), (0, 800))

    def test_upstream_overlap_and_missing_fields_rejected(self):
        data = hand()
        data["stages"][0]["factors"]["gasoline"]["upstream_value"] = 0
        with self.assertRaisesRegex(ScenarioError, "overlaps bundled"):
            analyze(data)
        data = split(hand())
        del data["stages"][0]["factors"]["electricity"]["upstream_source"]
        with self.assertRaisesRegex(ScenarioError, "electricity.upstream_source"):
            analyze(data)
        data = split(hand())
        data["stages"][0]["factors"]["gasoline"]["upstream_value"] = float("nan")
        with self.assertRaisesRegex(ScenarioError, "upstream_value"):
            analyze(data)

    def test_us_upstream_conversion_preserves_physical_answer_and_inventory_km(self):
        result = analyze(native_us(split(hand())), lang="en", units="us")
        self.assertEqual((result["baseline_total_kg"], result["improved_total_kg"]), (3430, 3170))
        self.assertEqual(result["input"]["baseline"]["lifecycle"]["replacement_events"][0]["distance_km"], 4000)
        self.assertAlmostEqual(result["input"]["stages"][0]["factors"]["gasoline"]["upstream_value"], 1)
        self.assertAlmostEqual(result["display"]["horizon_distance"], 10000 / KM_PER_MILE)

    def test_jump_crossing_is_not_a_fabricated_equality_root(self):
        data = simple()
        data["baseline"]["lifecycle"]["replacement_events"] = [event(200)]
        result = analyze(data)
        self.assertEqual(result["equality_points_km"], [])
        self.assertEqual(result["equality_intervals_km"], [])
        self.assertEqual(result["jump_crossovers"][0]["distance_km"], 5000)
        self.assertFalse(result["jump_crossovers"][0]["exact_equality"])
        self.assertEqual(result["sustained_breakeven_km"], 5000)
        at_event = [p for p in result["points"] if p["distance_km"] == 5000]
        self.assertEqual([p["baseline_kg"] for p in at_event], [100, 300])

    def test_equal_interval_open_endpoint_before_replacement(self):
        data = simple(100, 100)
        data["improved"]["lifecycle"]["replacement_events"] = [event(100)]
        result = analyze(data)
        self.assertEqual(result["equality_points_km"], [])
        self.assertEqual(result["equality_intervals_km"], [{"start_km": 0, "end_km": 5000, "start_inclusive": True, "end_inclusive": False}])
        self.assertIsNone(result["sustained_breakeven_km"])

    def test_jump_to_equality_then_equal_interval(self):
        data = simple()
        data["baseline"]["lifecycle"]["replacement_events"] = [event(100)]
        result = analyze(data)
        self.assertEqual(result["equality_points_km"], [])
        self.assertEqual(result["equality_intervals_km"], [{"start_km": 5000, "end_km": 10000, "start_inclusive": True, "end_inclusive": True}])
        self.assertEqual(result["sustained_breakeven_km"], 5000)

    def test_left_limit_equality_at_jump_is_not_right_continuous_equality(self):
        data = simple()
        data["baseline"]["energy_per_100km"] = {"gasoline": 1}
        factor = hand()["stages"][0]["factors"]["gasoline"]
        factor["value"] = 2
        data["stages"][0]["factors"]["gasoline"] = factor
        data["improved"]["lifecycle"]["replacement_events"] = [event(100)]
        result = analyze(data)
        self.assertEqual(result["equality_points_km"], [10000])
        self.assertEqual(result["sustained_breakeven_km"], 10000)

    def test_end_of_life_only_at_lifetime_and_credit_once(self):
        result = analyze(hand(), horizon_km=7000)
        self.assertEqual((result["baseline_total_kg"], result["improved_total_kg"]), (2870, 2986))
        for side in ("baseline", "improved"):
            self.assertEqual(result["lifecycle_breakdown_kg"][side]["end_of_life_processing"], 0)
            self.assertEqual(result["lifecycle_breakdown_kg"][side]["recycling_credit"], 0)
        self.assertEqual(result["lifecycle_metadata"]["coverage"], "observation_period")
        self.assertFalse(result["lifecycle_metadata"]["end_of_life_applied"])
        nearly = analyze(hand(), horizon_km=10000 - 1e-9)
        self.assertFalse(nearly["lifecycle_metadata"]["end_of_life_applied"])
        full = analyze(hand())
        self.assertEqual(full["lifecycle_breakdown_kg"]["improved"]["recycling_credit"], -200)

    def test_end_of_life_jump_can_create_sustained_benefit_without_equality(self):
        data = simple()
        data["baseline"]["lifecycle"]["end_of_life"]["processing_kg"] = sourced(200)
        result = analyze(data)
        self.assertEqual(result["equality_points_km"], [])
        self.assertEqual(result["jump_crossovers"][0]["distance_km"], 10000)
        self.assertEqual(result["sustained_breakeven_km"], 10000)
        self.assertIsNone(analyze(data, horizon_km=9999)["sustained_breakeven_km"])

    def test_inventory_missing_is_not_zero_and_sources_are_required(self):
        for field in ("distribution_kg", "maintenance_kg_per_km", "replacement_events", "end_of_life", "excluded_processes"):
            data = hand()
            data["improved"]["lifecycle"][field] = None
            with self.subTest(field=field), self.assertRaisesRegex(ScenarioError, f"improved.lifecycle.{field}"):
                analyze(data)
        data = hand()
        del data["baseline"]["lifecycle"]["production"]["battery_kg"]
        with self.assertRaisesRegex(ScenarioError, "production.battery_kg"):
            analyze(data)
        data = hand()
        data["baseline"]["lifecycle"]["distribution_kg"]["source"] = ""
        with self.assertRaisesRegex(ScenarioError, "distribution_kg.source"):
            analyze(data)
        for field, value in (("value", -1), ("value", float("nan")), ("kind", "official-by-default"), ("year", True), ("region", "")):
            data = hand()
            data["baseline"]["lifecycle"]["maintenance_kg_per_km"][field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ScenarioError, f"maintenance_kg_per_km.{field}"):
                analyze(data)

    def test_pair_boundary_allocation_exclusions_and_period_match(self):
        variants = [("boundary_id", "other", "boundary_id"), ("energy_factor_scope", "split", "energy_factor_scope"),
                    ("excluded_processes", ["different process"], "excluded_processes"), ("lifetime_years", 6, "lifetime_years")]
        for field, value, error in variants:
            data = hand()
            data["improved"]["lifecycle"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ScenarioError, error):
                analyze(data)
        data = hand()
        data["evaluation_years"] = 15
        with self.assertRaisesRegex(ScenarioError, "evaluation_years"):
            analyze(data)
        data = hand()
        del data["evaluation_years"]
        self.assertEqual(analyze(data)["evaluation_years"], 5)
        data = hand()
        data["improved"]["lifecycle"]["excluded_processes"] = [" CHARGING-STATION CONSTRUCTION ", "Road Construction"]
        self.assertEqual(analyze(data)["net_abatement_kg"], 260)

    def test_production_stage_length_and_invalid_events_rejected(self):
        data = hand()
        data["baseline"]["manufacturing_kg"] += 1
        with self.assertRaisesRegex(ScenarioError, "does not match manufacturing"):
            analyze(data)
        data = hand()
        data["stages"][0]["distance_km"] = 9000
        with self.assertRaisesRegex(ScenarioError, "must sum"):
            analyze(data)
        for value in (-1, float("nan"), 10001):
            data = hand()
            data["baseline"]["lifecycle"]["replacement_events"][0]["distance_km"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ScenarioError, "distance_km"):
                analyze(data)

    def test_cutoff_requires_zero_credit_and_pair_allocation_matches(self):
        data = hand()
        data["baseline"]["lifecycle"]["end_of_life"]["allocation_method"] = "cutoff"
        with self.assertRaisesRegex(ScenarioError, "cutoff allocation requires"):
            analyze(data)
        data["baseline"]["lifecycle"]["end_of_life"]["recycling_credit_kg"]["value"] = 0
        with self.assertRaisesRegex(ScenarioError, "allocation_method"):
            analyze(data)

    def test_full_fleet_metadata_and_truncated_export_rejection(self):
        result = analyze(hand())
        measure = fleet_measure(result, upfront_cost=100, net_cost=50)
        self.assertEqual(measure["abatement_t"], 2.6)
        self.assertEqual(measure["emissions_basis"], "cradle_to_grave")
        self.assertEqual(measure["lifecycle_coverage"], "complete")
        self.assertEqual(measure["lifecycle_allocation_method"], "avoided_burden")
        self.assertEqual(measure["lifetime_km"], 10000)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "full.csv"
            write_fleet_csv(measure, path)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["lifecycle_boundary_id"], "vehicle-fuel-cradle-to-grave-v1")
        with self.assertRaisesRegex(ScenarioError, "truncated"):
            fleet_measure(analyze(hand(), horizon_km=3000), upfront_cost=100, net_cost=50)

    def test_cn_us_ice_bev_hev_phev_examples_are_equivalent(self):
        expected = {"bev": 19650, "hev": 7810, "phev": 13350}
        for powertrain, kg in expected.items():
            answers = []
            for market in ("cn", "us"):
                data = json.loads((ROOT / f"examples/lifecycle/{market}-ice-vs-{powertrain}.json").read_text(encoding="utf-8"))
                result = analyze(data, lang="en", units="us" if market == "us" else "metric")
                answers.append(result["net_abatement_kg"])
                self.assertAlmostEqual(answers[-1], kg)
                self.assertEqual(result["lifecycle_metadata"]["coverage"], "complete")
            self.assertAlmostEqual(answers[0], answers[1])

    def test_fleet_lifetime_metadata_is_rounded_for_optimizer_interoperability(self):
        data = hand()
        data["evaluation_years"] = 15.000000000000002
        data["stages"][0]["distance_km"] = 289681.91999999998
        for side in ("baseline", "improved"):
            data[side]["lifecycle"]["lifetime_km"] = 289681.91999999998
            data[side]["lifecycle"]["lifetime_years"] = data["evaluation_years"]
        result = analyze(data)
        measure = fleet_measure(result, upfront_cost=100, net_cost=50)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fleet.csv"
            write_fleet_csv(measure, path)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["lifetime_km"], "289681.92")
            self.assertEqual(row["evaluation_years"], "15")
            for key in ("lifetime_km", "evaluation_years", "abatement_t"):
                self.assertGreaterEqual(Decimal(row[key]).as_tuple().exponent, -8)
        self.assertEqual(result["lifecycle_metadata"]["lifetime_km"], 289681.91999999998)

    def test_event_steps_sources_and_exclusions_are_exported(self):
        result = analyze(hand(), lang="en")
        chart = svg_chart(result)
        self.assertIn("Vertical steps are event jumps", chart)
        self.assertIn("road construction", chart)
        self.assertIn("avoided_burden", chart)
        self.assertEqual(len([p for p in result["points"] if p["distance_km"] == 5000]), 2)
        self.assertTrue(result["lifecycle_sources"]["baseline"][0]["factor"]["source"])
        self.assertEqual(result["input"]["improved"]["lifecycle"]["production"]["battery_kg"]["kind"], "synthetic")

    def test_cli_full_export_and_partial_rejection(self):
        with tempfile.TemporaryDirectory() as folder:
            full = subprocess.run([sys.executable, "-m", "vehicle_carbon_crossover", str(ROOT / "examples/lifecycle/hand-calculation.json"), "--lang", "en", "--out", folder,
                                   "--fleet-csv", str(Path(folder) / "fleet.csv"), "--upfront-cost", "100", "--net-cost", "50"], capture_output=True)
            self.assertEqual(full.returncode, 0, full.stderr.decode("utf-8"))
            self.assertEqual(json.loads(full.stdout)["lifecycle_metadata"]["coverage"], "complete")
            partial_path = Path(folder) / "should-not-exist.csv"
            partial = subprocess.run([sys.executable, "-m", "vehicle_carbon_crossover", str(ROOT / "examples/lifecycle/hand-calculation.json"), "--lang", "en", "--horizon-km", "3000",
                                      "--out", str(Path(folder) / "partial"), "--fleet-csv", str(partial_path), "--upfront-cost", "100", "--net-cost", "50"], capture_output=True)
            self.assertEqual(partial.returncode, 2)
            self.assertIn("truncated", partial.stderr.decode("utf-8"))
            self.assertFalse(partial_path.exists())


if __name__ == "__main__":
    unittest.main()
