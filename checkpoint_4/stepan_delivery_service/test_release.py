"""Release tests. From repo root: python -m unittest checkpoint_4.stepan_delivery_service.test_release -v."""
import csv
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from .api_adapter import app
from .delivery_service import estimate_delivery, list_routes, list_origins, list_destinations

class ReleaseTest(unittest.TestCase):
    def test_api_contract(self):
        c=TestClient(app)
        paths=c.get("/openapi.json").json()["paths"]
        self.assertIn("/logistics/delivery-routes",paths)
        self.assertNotIn("/logistics/routes",paths)  # reserved for Aleksandr
        self.assertNotIn("/forward",paths)
        req={"origin_port_id":"QAMES","dest_port_id":"BRPNG","cargo_t":40000}
        r=c.post("/logistics/estimate-ml",json=req)
        self.assertEqual(r.status_code,200,r.text)
        answer=r.json(); self.assertAlmostEqual(answer["estimated_cost_usd"],2484124.52,places=2)
        self.assertAlmostEqual(answer["delivery_days"],45.257,places=3)
        self.assertIsNone(answer["historical_argus_benchmark"])
        self.assertEqual(c.post("/logistics/estimate-ml",json={**req,"dest_port_id":"CNTAO"}).status_code,404)
        self.assertEqual(c.post("/logistics/estimate-ml",json={**req,"cargo_t":9999}).status_code,422)
        self.assertEqual(c.post("/logistics/estimate-ml",json={**req,"estimate_month":"2027-01"}).status_code,422)
        self.assertEqual(c.get("/logistics/delivery-routes?scenario=normal").status_code,200)
        self.assertEqual(c.get("/logistics/origins?scenario=normal").status_code,200)
        self.assertEqual(c.get("/logistics/destinations?origin_port_id=QAMES&scenario=normal").status_code,200)
    def test_all_routes_and_crosswalk(self):
        rs=list_routes(); self.assertEqual(len(rs),66)
        for r in rs:
            with self.subTest(route=r["route_id"]):
                x=estimate_delivery(r["origin_port_id"],r["dest_port_id"],40000,r["scenario"])
                self.assertGreater(x["estimated_cost_usd"],0)
                self.assertGreater(x["delivery_days"],0)
                if r["scenario"]=="no_red_sea": self.assertIsNone(x["statistical_estimate"])
        with (Path(__file__).parent/"data/reference/sasha_route_crosswalk.csv").open() as f:
            m=list(csv.DictReader(f))
        exact=[x for x in m if x["status"]=="same_port_pair"]
        ids={r["route_id"] for r in rs}
        self.assertEqual(len(m),26);self.assertEqual(len(exact),12)
        self.assertTrue(all(x["stepan_route_id"] in ids for x in exact))
