from pathlib import Path
import sys,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"scripts"),str(ROOT/"baseline/urea_logistics_module")]

try:
    from fastapi.testclient import TestClient
    from demo_delivery_ml_api import app
except ModuleNotFoundError as e:
    if e.name not in {"fastapi","starlette","pydantic","httpx"}:raise
    TestClient=None

@unittest.skipIf(TestClient is None,"Install API dependencies")
class FreightApiTest(unittest.TestCase):
    def setUp(self):self.client=TestClient(app)
    def test_api_round_trip(self):
        req={"origin_port_id":"QAMES","dest_port_id":"BRPNG","cargo_t":40000}
        r=self.client.post("/logistics/estimate-ml",json=req)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["route_id"],"634_76_normal")
        self.assertGreater(r.json()["estimated_cost_usd"],0)
        self.assertEqual(self.client.post("/logistics/estimate-ml",json={**req,"dest_port_id":"CNTAO"}).status_code,404)
        self.assertEqual(self.client.post("/logistics/estimate-ml",json={**req,"cargo_t":0}).status_code,422)
        self.assertEqual(self.client.post("/logistics/estimate-ml",json={**req,"estimate_month":"2027-01"}).status_code,422)
        self.assertIn("/logistics/calculate",self.client.get("/openapi.json").json()["paths"])
        self.assertIn("/logistics/estimate-ml",self.client.get("/openapi.json").json()["paths"])
        self.assertNotIn("/forward",self.client.get("/openapi.json").json()["paths"])
if __name__=="__main__":unittest.main()
