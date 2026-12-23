import math
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from logistics import LogisticsError, calculate_delivery, list_ports, list_routes, list_origins, list_destinations
from logistics.database import build_database, connect, DEFAULT_SNAPSHOT


class CalculatorTest(unittest.TestCase):
    def assert_code(self, code, *args, **kwargs):
        with self.assertRaises(LogisticsError) as ctx:
            calculate_delivery(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)

    def test_workbook_reference(self):
        r = calculate_delivery("QAMES", "BRPNG", 40000, departure_date="2026-02-05")
        self.assertEqual(r["vessel_class"], "Supramax")
        self.assertEqual(r["distance_nm"], 8513)
        self.assertAlmostEqual(r["delivery_days"], 45.257, places=3)
        self.assertAlmostEqual(r["total_cost_usd"], 1433827.35, places=2)
        self.assertEqual(r["cost_usd_per_t"], 35.85)
        self.assertEqual(r["freight_usd_per_t"], 29.85)
        self.assertIsNone(r["benchmark"])  # public release: commercial rows withheld

    def test_all_directed_routes(self):
        routes = list_routes()
        self.assertEqual(len(routes), 66)
        self.assertEqual(len({(r["origin_port_id"], r["dest_port_id"]) for r in routes}), 33)
        self.assertEqual(len(list_ports()), 27)
        for route in routes:
            with self.subTest(route=route["route_id"]):
                r = calculate_delivery(route["origin_port_id"], route["dest_port_id"], 30000, route["scenario"])
                self.assertEqual(r["route_id"], route["route_id"])
                self.assertGreater(r["delivery_days"], 0)
                self.assertGreater(r["total_cost_usd"], 0)
                self.assertAlmostEqual(r["cost_usd_per_t"], r["total_cost_usd"]/30000, delta=0.0051)
                self.assertAlmostEqual(r["charter_days"], r["delivery_days"] + r["time_breakdown"]["ballast_days"], delta=0.002)
                b = r["cost_breakdown_usd"]
                self.assertAlmostEqual(r["total_cost_usd"], b["freight"] + b["cargo_handling"], delta=0.02)

    def test_region_filter(self):
        r = list_routes("GULF", "BRAZIL", "normal")
        self.assertEqual({x["origin_port_id"] for x in r}, {"QAMES", "SAJUB"})

    def test_cascading_options_exactly_match_route_whitelist(self):
        for scenario in (None, "normal", "no_red_sea"):
            routes = list_routes(scenario=scenario)
            origins = list_origins(scenario)
            expected_origins = {x["origin_port_id"] for x in routes}
            self.assertEqual(len(origins), len(expected_origins))
            self.assertEqual({x["port_id"] for x in origins}, expected_origins)
            flattened = set()
            for origin in origins:
                options = list_destinations(origin["port_id"], scenario)
                expected = {x["dest_port_id"] for x in routes if x["origin_port_id"] == origin["port_id"]}
                self.assertEqual({x["port_id"] for x in options}, expected)
                self.assertEqual(len(options), origin["destination_count"])
                for dest in options:
                    self.assertEqual(len(dest["scenarios"]), len(set(dest["scenarios"])))
                    self.assertEqual(set(dest["scenarios"]), {x["scenario"] for x in dest["route_options"]})
                    for opt in dest["route_options"]:
                        flattened.add((origin["port_id"], dest["port_id"], opt["scenario"], opt["route_id"]))
            self.assertEqual(flattened, {
                (r["origin_port_id"], r["dest_port_id"], r["scenario"], r["route_id"])
                for r in routes
            })

    def test_destination_lookup_and_stale_selection(self):
        self.assertEqual(len(list_origins()), 13)
        self.assertEqual({x["port_id"] for x in list_destinations("QAMES")}, {"AUGEX", "BRPNG", "MXVER", "USMSY"})
        self.assertEqual(list_destinations("BRPNG"), [])
        with self.assertRaises(LogisticsError) as ctx:
            list_destinations("BAD")
        self.assertEqual(ctx.exception.code, "UNKNOWN_PORT")
        self.assert_code("ROUTE_NOT_FOUND", "CNTAO", "BRPNG", 40000)

    def test_vessel_and_capacity_boundaries(self):
        self.assertEqual(calculate_delivery("QAMES", "BRPNG", 10000)["vessel_class"], "Handysize")
        self.assertEqual(calculate_delivery("QAMES", "BRPNG", 33660)["vessel_class"], "Handysize")
        self.assertEqual(calculate_delivery("QAMES", "BRPNG", 33661)["vessel_class"], "Supramax")
        self.assertEqual(calculate_delivery("QAMES", "BRPNG", 57500)["vessel_class"], "Supramax")
        self.assertEqual(calculate_delivery("QAMES", "BRPNG", 57501)["vessel_class"], "Panamax")
        self.assertEqual(calculate_delivery("QAMES", "BRPNG", 69285)["vessel_class"], "Panamax")
        self.assert_code("UNSUPPORTED_CARGO", "QAMES", "BRPNG", 9999)
        self.assert_code("UNSUPPORTED_CARGO", "QAMES", "BRPNG", 69286)

    def test_scenario(self):
        normal = calculate_delivery("OM_SUR_PROXY", "TRMER", 30000)
        bypass = calculate_delivery("OM_SUR_PROXY", "TRMER", 30000, "no_red_sea")
        self.assertAlmostEqual(normal["distance_nm"], 2962.7)
        self.assertAlmostEqual(bypass["distance_nm"], 11573.4)
        self.assertGreater(bypass["delivery_days"], normal["delivery_days"])
        self.assertGreater(bypass["cost_usd_per_t"], normal["cost_usd_per_t"])
        self.assertGreater(normal["cost_breakdown_usd"]["canals"], 0)
        self.assertEqual(bypass["cost_breakdown_usd"]["canals"], 0)

    def test_additional_cost_and_price_snapshot(self):
        a = calculate_delivery("QAMES", "BRPNG", 40000)
        b = calculate_delivery("QAMES", "BRPNG", 40000, extra_cost_usd=1000, departure_date="2027-01-01")
        self.assertEqual(a["delivery_days"], b["delivery_days"])
        self.assertAlmostEqual(b["total_cost_usd"]-a["total_cost_usd"], 1000/0.95, delta=0.02)
        self.assertEqual(b["pricing"]["snapshot_id"], DEFAULT_SNAPSHOT)
        self.assertEqual(b["pricing"]["requested_departure_date"], "2027-01-01")

    def test_bad_inputs(self):
        for cargo in (0, -1, math.nan, math.inf, True, "40000"):
            with self.subTest(cargo=cargo):
                self.assert_code("INVALID_INPUT", "QAMES", "BRPNG", cargo)
        self.assert_code("INVALID_INPUT", "QAMES", "QAMES", 30000)
        self.assert_code("INVALID_INPUT", "QAMES", "BRPNG", 30000, "wrong")
        self.assert_code("INVALID_INPUT", "QAMES", "BRPNG", 30000, departure_date="2026-02-30")
        self.assert_code("INVALID_INPUT", "QAMES", "BRPNG", 30000, extra_cost_usd=-1)
        self.assert_code("UNKNOWN_PORT", "BAD", "BRPNG", 30000)
        self.assert_code("ROUTE_NOT_FOUND", "BRPNG", "QAMES", 30000)
        self.assert_code("SNAPSHOT_NOT_FOUND", "QAMES", "BRPNG", 30000, snapshot_id="bad")

    def test_candidate_warning(self):
        r = calculate_delivery("CNTAO", "INIXY", 60000)
        self.assertEqual(r["trade_evidence"], "candidate")
        self.assertTrue(any("not confirmed" in w for w in r["warnings"]))

    def test_build_and_missing_rates(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build_database(Path(temp)/"test.sqlite3")
            with closing(connect(path)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM logistics_regions").fetchone()[0], 19)
            with self.assertRaises(FileExistsError):
                build_database(path)
            a = calculate_delivery("QAMES", "BRPNG", 40000, db_path=path)
            self.assertEqual(a["total_cost_usd"], 1433827.35)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("DELETE FROM logistics_fuel_rates WHERE hub_id='Fujairah'")
            self.assert_code("DATA_UNAVAILABLE", "QAMES", "BRPNG", 40000, db_path=path)


if __name__ == "__main__":
    unittest.main()
