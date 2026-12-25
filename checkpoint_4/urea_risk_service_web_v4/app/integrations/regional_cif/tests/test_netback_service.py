import json
import sqlite3
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from netback_service import forecast_netback, regional_cif, supported_routes
from adaptive_intervals import scenarios, month_columns, ROOT

class NetbackTests(unittest.TestCase):
    def setUp(self):
        self.base=dict(war_gulf_pct=.1,war_red_sea_pct=.1,cargo_insurance_usd_t=1)
    def test_api_internal(self):
        r=forecast_netback('Saudi Arabia','India','2023-09',**self.base)
        self.assertEqual(len(r['forecasts']),3)
        json.dumps(r,allow_nan=False)
        self.assertEqual(len(supported_routes()),26)
        for f in r['forecasts']:
            self.assertLessEqual(f['p10'],f['p50']);self.assertLessEqual(f['p50'],f['p90'])
            self.assertAlmostEqual(f['marine_netback']['p50'],f['p50']-r['quote']['delivery_usd_t'])
            self.assertAlmostEqual(f['point_marine_netback'],f['point_cif']-r['quote']['delivery_usd_t'])
            self.assertIsNone(f['plant_margin'])
    def test_factory_margin(self):
        r=forecast_netback('Saudi Arabia','India','2023-09',inland_cost_usd_t=10,production_variable_cost_usd_t=100,**self.base)
        f=r['forecasts'][0]
        self.assertAlmostEqual(f['plant_margin']['p50'],f['marine_netback']['p50']-110)
        with self.assertRaises(ValueError):forecast_netback('Saudi Arabia','India','2023-09',production_variable_cost_usd_t=100,**self.base)
    def test_blocked(self):
        a=forecast_netback('Saudi Arabia','India','2023-09',hormuz_closed=True,**self.base)
        self.assertEqual(a['quote']['status'],'blocked')
        for f in a['forecasts']:
            self.assertIsNone(f['marine_netback']);self.assertIsNone(f['applied_delivery_usd_t'])
        self.assertEqual(forecast_netback('Oman','India','2023-09',hormuz_closed=True,**self.base)['quote']['status'],'estimated')
    def test_external_only_explicit(self):
        with self.assertRaises(ValueError):regional_cif('Saudi Arabia','India','2026-09')
        rows=[dict(as_of='2026-09',target_month=str(pd.Period('2026-09','M')+h),horizon=h,p10=300,p50=400,p90=500) for h in (1,2,3)]
        kw=dict(external_prices=rows,price_basis='FOB',price_source='test')
        r=forecast_netback('Saudi Arabia','India','2026-09',**kw,**self.base)
        self.assertEqual(r['forecasts'][0]['marine_netback']['p50'],400)
        kw['price_basis']='CIF'
        r=forecast_netback('Saudi Arabia','India','2026-09',**kw,**self.base)
        self.assertLess(r['forecasts'][0]['marine_netback']['p50'],400)
        with self.assertRaises(ValueError):forecast_netback('Saudi Arabia','India','2026-09',external_prices=rows,**self.base)
        rows[0]['target_month']='2026-11'
        with self.assertRaises(ValueError):forecast_netback('Saudi Arabia','India','2026-09',**kw,**self.base)
    def test_incomplete_and_invalid(self):
        with self.assertRaises(KeyError):forecast_netback('China','India','2023-09',**self.base)
        with self.assertRaises(ValueError):forecast_netback('Saudi Arabia','India','2023-09',bdi=1200,**self.base)
    def test_calibration_no_leakage(self):
        history=month_columns(pd.read_csv(ROOT/'reports/interval_residual_history.csv'))
        t=pd.Period('2022-09','M')
        a,n,last=scenarios([300],history,t,3,.1)
        self.assertLessEqual(pd.Period(last,'M'),t-2)
        history.loc[history.target_month>t-2,'scaled_error']=100000
        b,_,_=scenarios([300],history,t,3,.1)
        np.testing.assert_array_equal(a,b)
        self.assertTrue(np.all(np.diff(a[0])>=0))
    def test_report_and_schema(self):
        d=pd.read_csv(ROOT/'reports/netback_scenarios_asof_2023_09.csv')
        self.assertEqual(len(d),252)
        self.assertTrue(d[d.status=='blocked'].netback_p50.isna().all())
        db=sqlite3.connect(':memory:')
        db.executescript((ROOT/'schema.sql').read_text())
        self.assertEqual(len(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()),8)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO logistics_route_variant VALUES ('missing','normal',1,0,0,0)")
        db.close()

if __name__=='__main__':unittest.main()
