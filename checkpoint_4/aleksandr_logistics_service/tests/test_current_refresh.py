import json
import unittest
from pathlib import Path
import pandas as pd
from fastapi.testclient import TestClient
import integrated_cif as ic
import netback_service as ns
import current_service as cs
from api_adapter import app

ROOT=Path(__file__).resolve().parents[1]
REFRESH=ROOT/'reports/refresh'

@unittest.skipUnless((REFRESH/'live_cif_forecast.csv').is_file(), 'Run CP4 refresh test/live first')
class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.snap=ns.live_snapshot()
        self.t=pd.Period(self.snap.as_of.iloc[0],'M')
        self.pair=self.snap[['origin','dest']].iloc[0].to_dict()
        self.origin=self.pair['origin'];self.dest=self.pair['dest']

    def test_isolation(self):
        a=ic.input_frames()[0]
        b=ic.input_frames(posttest=True)[0]
        self.assertEqual(a.date.max(),ic.CUTOFF)
        self.assertGreater(b.date.max(),ic.CUTOFF)
        self.assertEqual(len(a),2652)
        self.assertEqual(len(b),len(a)+len(pd.read_csv(ROOT/'data/cif_refresh/route_cif_posttest.csv')))
        self.assertTrue(b.date.is_monotonic_increasing)
        self.assertFalse(b.duplicated(['date','origin','dest']).any())

    def test_raw_postcutoff_cache(self):
        from download_cif import validate_response
        from prepare_cif import prepare
        path=ROOT/'data/cif_refresh'
        meta=json.loads((path/'download_status.json').read_text())
        self.assertTrue(meta['all_downloaded'])
        self.assertFalse(meta['holdout_excluded'])
        files=sorted((path/'cache').glob('*.json'))
        self.assertEqual([x.stem for x in files],meta['completed_months'])
        raw=pd.DataFrame([r for f in files for r in validate_response(json.loads(f.read_text()),f.stem)])
        expected=prepare(raw,meta['start'],meta['end'])
        actual=pd.read_csv(path/'route_cif_posttest.csv',parse_dates=['date'])
        pd.testing.assert_frame_equal(expected[['date','origin','dest','cif_usd_t','tonnes']],
                                      actual[['date','origin','dest','cif_usd_t','tonnes']],check_dtype=False)

    def test_all_current_routes(self):
        pairs=ns.supported_routes()
        for pair in pairs:
            result=cs.forecast_current_netback(pair['origin'],pair['dest'])
            self.assertEqual(len(result['forecasts']),3)
            self.assertEqual(result['quote']['extra_wait_days'],0)
            for row in result['forecasts']:
                if result['forecast_mode']=='global_fob_proxy':
                    self.assertEqual(row['applied_delivery_usd_t'],0)
                else:
                    self.assertAlmostEqual(row['point_cif']-row['applied_delivery_usd_t'],row['point_marine_netback'])

    def test_test_cutoff_and_outcomes(self):
        d=pd.read_csv(REFRESH/'final_test_predictions.csv')
        target=pd.PeriodIndex(d.target_month,freq='M')
        orig=pd.PeriodIndex(d.as_of,freq='M')
        fit=pd.PeriodIndex(d.fit_target_end,freq='M')
        lisa_fit=pd.PeriodIndex(d.lisa_fit_target_end,freq='M')
        self.assertTrue((target>ic.CUTOFF).all())
        self.assertTrue((fit<=ic.CUTOFF).all())
        self.assertTrue((lisa_fit<=ic.CUTOFF).all())
        self.assertTrue((fit<=orig-2).all())
        self.assertTrue((pd.PeriodIndex(d.last_month,freq='M')<=orig-2).all())
        self.assertTrue((target<=self.t-2).all())
        sel={int(k):v for k,v in json.loads((REFRESH/'frozen_selection.json').read_text()).items()}
        self.assertTrue((d.method==d.horizon.map(sel)).all())

    def test_snapshot_current_and_h4(self):
        d=self.snap
        self.assertEqual(set(d.horizon),{1,2,3,4})
        self.assertTrue((pd.PeriodIndex(d.target_month,freq='M')==self.t+d.horizon.to_numpy()).all())
        self.assertTrue(d.groupby('route').horizon.nunique().eq(4).all())
        self.assertTrue((d.p10<=d.p50).all() and (d.p50<=d.p90).all())
        self.assertTrue((d.point_cif-d.foB_p50*d.spread_multiplier).abs().lt(1e-8).all())
        self.assertTrue(d.loc[d.horizon.eq(4),'lisa_model'].str.contains('own_h4_extension').all())
        self.assertTrue((pd.PeriodIndex(d.last_month,freq='M')<=self.t-2).all())

    def test_issue_month_dates_and_no_manual_delay(self):
        r=cs.forecast_current_netback(self.origin,self.dest,request_month=str(self.t+1),
                inland_cost_usd_t=5,production_variable_cost_usd_t=100)
        self.assertEqual(r['effective_observation_month'],ns._iso(self.t))
        self.assertEqual(r['request_month'],ns._iso(self.t+1))
        self.assertEqual([x['target_month'] for x in r['forecasts']],[ns._iso(self.t+h) for h in (2,3,4)])
        self.assertEqual([x['observation_horizon'] for x in r['forecasts']],[2,3,4])
        self.assertEqual(r['quote']['extra_wait_days'],0)
        self.assertEqual(r['quote']['baseline_port_wait_days'],3)
        for x in r['forecasts']:
            self.assertAlmostEqual(x['point_cif']-x['applied_delivery_usd_t']-105,x['point_plant_margin'])
        self.assertIn('own_h4_extension',r['forecasts'][-1]['fob_model'])
        self.assertLessEqual(pd.Period(r['market']['bdi_month'],'M'),self.t)
        self.assertLessEqual(pd.Period(r['market']['brent_month'],'M'),self.t)
        
    def test_current_api(self):
        client=TestClient(app)
        payload=dict(origin=self.origin,destination=self.dest,request_month=str(self.t+1))
        response=client.post('/logistics/current-netback',json=payload)
        self.assertEqual(response.status_code,200,response.text[:500])
        self.assertEqual(response.json()['forecast_mode'],'regional_cif_from_lisa')
        self.assertEqual(client.post('/logistics/current-netback',json={**payload,'extra_wait_days':3}).status_code,422)

    def test_missing_route_and_blocked(self):
        pair=next(r for r in ns.supported_routes() if r['via_hormuz'])
        blocked=cs.forecast_current_netback(pair['origin'],pair['dest'],hormuz_closed=True)
        self.assertEqual(blocked['quote']['status'],'blocked')
        self.assertTrue(all(x['marine_netback'] is None for x in blocked['forecasts']))
        active=set(zip(self.snap.origin,self.snap.dest))
        missing=[r for r in ns.supported_routes() if (r['origin'],r['dest']) not in active]
        if missing:
            r=missing[0]
            current=cs.forecast_current_netback(r['origin'],r['dest'])
            self.assertEqual(current['forecast_mode'],'global_fob_proxy')
            self.assertTrue(all(x['applied_delivery_usd_t']==0 for x in current['forecasts']))

if __name__=='__main__':unittest.main()
