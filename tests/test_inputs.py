import csv
import json
import tempfile
import unittest
from pathlib import Path

from main import (
    build_baseline_route,
    build_distance_matrix,
    calculate_emissions,
    calculate_operating_costs,
    calculate_total_waste,
    find_optimal_route,
    read_venues,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HEADER = "venue,visitor_flow,food_supply_kg,waste_rate,measured_waste_kg,x,y"
CENTRE = "Treatment Centre,0,0,0,,0,0"
ARENA = "Arena,100,1000,0.20,,3,4"


def load(*lines):
    """Read venues from CSV lines through a temporary file."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "venues.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return read_venues(path)


def load_config():
    with open(PROJECT_ROOT / "config.json", encoding="utf-8") as file:
        return json.load(file)


class WasteInputTests(unittest.TestCase):
    def test_waste_rate_changes_waste_and_cost(self):
        config = load_config()
        high = calculate_total_waste(load(HEADER, CENTRE, ARENA))
        low = calculate_total_waste(load(HEADER, CENTRE, "Arena,100,1000,0.10,,3,4"))

        self.assertAlmostEqual(high, 200)
        self.assertAlmostEqual(low, 100)
        self.assertLess(
            calculate_operating_costs(10, low, "diesel", config)["total_cost_gbp"],
            calculate_operating_costs(10, high, "diesel", config)["total_cost_gbp"],
        )

    def test_measured_waste_replaces_the_estimate(self):
        venue = load(HEADER, CENTRE, "Arena,100,1000,0.20,150,3,4")[1]
        self.assertEqual((venue["waste_kg"], venue["waste_source"]), (150, "measured"))

    def test_measured_zero_is_kept(self):
        venue = load(HEADER, CENTRE, "Arena,100,1000,0.20,0,3,4")[1]
        self.assertEqual((venue["waste_kg"], venue["waste_source"]), (0, "measured"))

    def test_project_data_total_is_unchanged(self):
        venues = read_venues(PROJECT_ROOT / "data" / "venues.csv")
        self.assertAlmostEqual(calculate_total_waste(venues), 4040)


class RouteInputTests(unittest.TestCase):
    def test_new_venue_enters_both_routes(self):
        venues = load(HEADER, CENTRE, ARENA, "Hall,50,500,0.2,,6,1", "Museum,20,300,0.2,,1,7")
        optimal, _ = find_optimal_route(venues, build_distance_matrix(venues))

        self.assertEqual(build_baseline_route(venues), [0, 1, 2, 3, 0])
        self.assertEqual(sorted(optimal), [0, 0, 1, 2, 3])

    def test_treatment_centre_can_be_on_any_line(self):
        venues = load(HEADER, ARENA, CENTRE, "Hall,50,500,0.2,,6,1")
        self.assertEqual(
            [venue["venue"] for venue in venues], ["Treatment Centre", "Arena", "Hall"]
        )


class InputCheckTests(unittest.TestCase):
    def assert_rejected(self, message, *lines):
        with self.assertRaisesRegex(ValueError, message):
            load(*lines)

    def test_missing_column(self):
        self.assert_rejected("missing column.*waste_rate", "venue,visitor_flow,food_supply_kg,x,y")

    def test_bad_values(self):
        cases = {
            "Arena,100,1000,1.2,,3,4": "line 3: 'waste_rate' must be at most 1",
            "Arena,100,1000,-0.1,,3,4": "line 3: 'waste_rate' must be at least 0",
            "Arena,100,-5,0.2,,3,4": "line 3: 'food_supply_kg' must be at least 0",
            "Arena,100,1000,0.2,-1,3,4": "line 3: 'measured_waste_kg' must be at least 0",
            "Arena,100,abc,0.2,,3,4": "line 3: 'food_supply_kg' must be a number",
            "Arena,100,1000,nan,,3,4": "line 3: 'waste_rate' must be finite",
        }
        for line, message in cases.items():
            with self.subTest(line=line):
                self.assert_rejected(message, HEADER, CENTRE, line)

    def test_treatment_centre_is_required(self):
        self.assert_rejected("needs one row named", HEADER, ARENA)

    def test_duplicate_venue(self):
        self.assert_rejected("duplicate venue", HEADER, CENTRE, ARENA, ARENA)


class ParameterTests(unittest.TestCase):
    def test_emissions_follow_energy_use(self):
        vehicle = {"energy_use_per_100_km": 20, "emission_factor_kg_co2e_per_unit": 2.5}
        self.assertAlmostEqual(calculate_emissions(100, vehicle), 50)

    def test_every_number_in_config_has_a_matching_source_row(self):
        config = load_config()
        expected = {f"costs.{key}": value for key, value in config["costs"].items()}
        for name, vehicle in config["vehicles"].items():
            for key, value in vehicle.items():
                if key != "energy_unit":
                    expected[f"vehicles.{name}.{key}"] = value

        path = PROJECT_ROOT / "data" / "parameter_sources.csv"
        with open(path, encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))

        self.assertEqual({row["parameter"]: float(row["value"]) for row in rows}, expected)
        for row in rows:
            self.assertIn(row["status"], {"measured", "cited", "derived", "assumed"})
            if row["status"] != "assumed":
                self.assertTrue(row["url"], row["parameter"])


if __name__ == "__main__":
    unittest.main()
