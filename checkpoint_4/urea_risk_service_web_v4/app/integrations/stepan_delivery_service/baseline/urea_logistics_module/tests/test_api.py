"""Run after installing requirements-test.txt."""
import unittest

try:
    from fastapi.testclient import TestClient
    from demo_app import app
except ModuleNotFoundError as e:
    if e.name not in {"fastapi", "pydantic", "httpx", "starlette"}:
        raise
    TestClient = None


@unittest.skipIf(TestClient is None, "Install requirements-test.txt for API tests")
class ApiTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_calculate(self):
        r = self.client.post("/logistics/calculate", json={
            "origin_port_id": "QAMES", "dest_port_id": "BRPNG", "cargo_t": 40000,
            "departure_date": "2026-02-05",
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["total_cost_usd"], 1433827.35)
        self.assertEqual(r.json()["pricing"]["requested_departure_date"], "2026-02-05")

    def test_routes_and_ports(self):
        r = self.client.get("/logistics/delivery-routes", params={
            "origin_region_id": "GULF", "dest_region_id": "BRAZIL", "scenario": "normal",
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()), 2)
        self.assertEqual(len(self.client.get("/logistics/ports").json()), 27)

    def test_error_cases(self):
        base = {"origin_port_id": "QAMES", "dest_port_id": "BRPNG", "cargo_t": 40000}
        r = self.client.post("/logistics/calculate", json={**base, "cargo_t": 0})
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/logistics/calculate", json={**base, "cargo_t": 9999})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"]["code"], "UNSUPPORTED_CARGO")
        r = self.client.post("/logistics/calculate", json={**base, "origin_port_id": "BAD"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["detail"]["code"], "UNKNOWN_PORT")

    def test_cascading_dropdown_http(self):
        origins = self.client.get("/logistics/origins")
        self.assertEqual(origins.status_code, 200, origins.text)
        self.assertEqual(len(origins.json()), 13)
        response = self.client.get("/logistics/destinations", params={"origin_port_id": "QAMES"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual({x["port_id"] for x in response.json()}, {"AUGEX", "BRPNG", "MXVER", "USMSY"})
        self.assertTrue(all(x["scenarios"] == ["normal", "no_red_sea"] for x in response.json()))
        filtered = self.client.get("/logistics/destinations", params={
            "origin_port_id": "QAMES", "scenario": "no_red_sea"
        })
        self.assertTrue(all(x["scenarios"] == ["no_red_sea"] for x in filtered.json()))
        self.assertEqual(self.client.get("/logistics/destinations", params={"origin_port_id": "BRPNG"}).json(), [])
        unknown = self.client.get("/logistics/destinations", params={"origin_port_id": "BAD"})
        self.assertEqual(unknown.status_code, 404)
        self.assertEqual(unknown.json()["detail"]["code"], "UNKNOWN_PORT")
        stale = self.client.post("/logistics/calculate", json={
            "origin_port_id": "CNTAO", "dest_port_id": "BRPNG", "cargo_t": 40000
        })
        self.assertEqual(stale.status_code, 404)
        self.assertEqual(stale.json()["detail"]["code"], "ROUTE_NOT_FOUND")
        self.assertNotIn("total_cost_usd", stale.json())

    def test_openapi(self):
        r = self.client.get("/openapi.json")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("/logistics/calculate", r.json()["paths"])
        self.assertNotIn("/forward", r.json()["paths"])


if __name__ == "__main__":
    unittest.main()
