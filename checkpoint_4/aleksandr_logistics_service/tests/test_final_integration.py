import importlib.util
import json
import sqlite3
import unittest
from netback_service import supported_routes, forecast_netback
from db_example import init_db,store_result

API=all(importlib.util.find_spec(m) is not None for m in ['fastapi','httpx','pydantic'])

class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.base=dict(origin='Saudi Arabia',destination='India',as_of='2023-09',
                       war_gulf_pct=.1,cargo_insurance_usd_t=1)
    def test_all_supported_external_routes(self):
        prices=[dict(as_of='2026-09',target_month=m,horizon=h,p10=350,p50=400,p90=450)
                for h,m in enumerate(['2026-10','2026-11','2026-12'],1)]
        for r in supported_routes():
            for case in ('normal','no_red_sea'):
                result=forecast_netback(r['origin_country'],r['dest_country'],'2026-09',scenario=case,
                         external_prices=prices,price_basis='CIF',price_source='Synthetic test only',
                         war_gulf_pct=.1,war_red_sea_pct=.1,cargo_insurance_usd_t=1)
                self.assertEqual(len(result['forecasts']),3)
                json.dumps(result,allow_nan=False)
    def test_direct_bad_inputs(self):
        for name,value in [('hormuz_closed','false'),('bdi',True),('as_of',None)]:
            kwargs=dict(self.base,**{name:value})
            if name=='bdi':kwargs['brent_usd_bbl']=60.
            with self.assertRaises((ValueError,TypeError)):forecast_netback(**kwargs)
        with self.assertRaises(ValueError):forecast_netback(**dict(self.base,hormuz_closed=True,war_gulf_pct=-1))
    def test_db_actual_roundtrip(self):
        with sqlite3.connect(':memory:') as db:
            init_db(db)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM logistics_route').fetchone()[0],26)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM regional_cif_observation').fetchone()[0],2652)
            result=forecast_netback(**self.base,inland_cost_usd_t=10,production_variable_cost_usd_t=100)
            key=store_result(db,result,plant_id='example_plant')
            rows=db.execute('SELECT marine_p50,point_margin FROM logistics_netback_forecast WHERE run_id=? ORDER BY horizon',(key,)).fetchall()
            self.assertEqual(len(rows),3)
            self.assertAlmostEqual(rows[0][0],result['forecasts'][0]['marine_netback']['p50'])
            self.assertAlmostEqual(rows[0][1],result['forecasts'][0]['point_plant_margin'])
            blocked=forecast_netback(**self.base,hormuz_closed=True)
            key2=store_result(db,blocked)
            self.assertEqual(db.execute('SELECT marine_p50 FROM logistics_netback_forecast WHERE run_id=?',(key2,)).fetchall(),[(None,)]*3)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
            with self.assertRaises(sqlite3.IntegrityError):store_result(db,result,run_id=key)
    @unittest.skipUnless(API,'Optional API dependencies not installed')
    def test_http_actual(self):
        from fastapi.testclient import TestClient
        from api_adapter import app
        client=TestClient(app)
        self.assertEqual(len(client.get('/logistics/routes').json()),26)
        response=client.post('/logistics/netback',json=self.base)
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()['forecasts']),3)
        response=client.post('/logistics/netback',json={**self.base,'origin':'China'})
        self.assertEqual(response.status_code,404)
        response=client.post('/logistics/netback',json={**self.base,'as_of':'2026-09'})
        self.assertEqual(response.status_code,422)
        response=client.post('/logistics/netback',json={**self.base,'hormuz_closed':True})
        self.assertEqual(response.status_code,200)
        self.assertIsNone(response.json()['forecasts'][0]['marine_netback'])
        response=client.post('/logistics/netback',json={**self.base,'hormuz_closed':'false'})
        self.assertEqual(response.status_code,422)
        response=client.post('/logistics/netback',json={**self.base,'as_of':'2026-09','price_basis':'FOB','price_source':'test fixture',
          'external_prices':[dict(as_of='2026-09',target_month=m,horizon=h,p10=300,p50=400,p90=500) for h,m in enumerate(['2026-10','2026-11','2026-12'],1)]})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['forecasts'][0]['marine_netback']['p50'],400.)
