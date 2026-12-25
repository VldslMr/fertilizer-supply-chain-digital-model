import unittest
from logistics_service import list_routes, market_inputs, quote_route, netback, monthly_netback

class LogisticsTests(unittest.TestCase):
    def setUp(self):
        self.base=dict(bdi=1300,brent_usd_bbl=75,war_gulf_pct=0.06,war_red_sea_pct=0.4)
    def test_routes(self):
        r=list_routes()
        self.assertEqual(len(r),52)
        self.assertEqual(len({(v['origin'],v['dest']) for v in r}),26)
        for v in r:
            q=quote_route(v['origin'],v['dest'],scenario=v['scenario'],**self.base)
            self.assertGreater(q['freight_usd_t'],0)
            self.assertAlmostEqual(q['freight_usd_t'],sum(q[k] for k in ['hire_usd_t','fuel_usd_t','fees_usd_t','hull_war_risk_usd_t']),places=7)
    def test_closed_hormuz(self):
        self.assertEqual(quote_route('Jubail (SA)','Kandla (IN)',hormuz_closed=True,**self.base)['status'],'blocked')
        self.assertEqual(quote_route('Sur (OM)','Kandla (IN)',hormuz_closed=True,**self.base)['status'],'estimated')
    def test_bypass(self):
        a=quote_route('Jubail (SA)','Antwerp (BE)',**self.base)
        b=quote_route('Jubail (SA)','Antwerp (BE)',scenario='no_red_sea',**self.base)
        self.assertGreater(b['sea_days_one_way'],a['sea_days_one_way'])
        self.assertFalse(b['via_suez'])
    def test_invalid(self):
        with self.assertRaises(KeyError): quote_route('London','Kandla (IN)',**self.base)
        with self.assertRaises(ValueError): quote_route('Jubail (SA)','Kandla (IN)',bdi=1200,brent_usd_bbl=70)
        with self.assertRaises(ValueError): quote_route('Jubail (SA)','Kandla (IN)',bdi=-1,brent_usd_bbl=70)
    def test_market_no_future(self):
        self.assertEqual(market_inputs('2022-01')['market_month'],'2022-01-01')
        self.assertEqual(market_inputs('2026-12')['stale_months'],3)
        with self.assertRaises(ValueError): market_inputs('2014-12')
    def test_netback(self):
        self.assertEqual(netback(basis='FOB',p10=350,p50=400,p90=450)['p50_usd_t'],400)
        self.assertEqual(netback(basis='CIF',p10=350,p50=400,p90=450,delivery_usd_t=50)['p50_usd_t'],350)
        with self.assertRaises(ValueError): netback(basis='FOB',p10=350,p50=400,p90=450,delivery_usd_t=50)
        with self.assertRaises(ValueError): netback(basis='CIF',p10=450,p50=400,p90=350,delivery_usd_t=50)
    def test_monthly(self):
        rows=[dict(as_of='2026-09-01',target_month=f'2026-{9+h:02}-01',horizon=h,p10=350,p50=400,p90=450) for h in (1,2,3)]
        self.assertEqual(len(monthly_netback(rows,basis='FOB')),3)
        with self.assertRaises(ValueError): monthly_netback(rows,basis='CIF')
        quotes={r['target_month']:dict(status='estimated',delivery_usd_t=50) for r in rows}
        self.assertEqual(monthly_netback(rows,basis='CIF',quotes=quotes)[1]['p50_usd_t'],350)
        quotes[rows[1]['target_month']]['status']='blocked'
        with self.assertRaises(ValueError): monthly_netback(rows,basis='CIF',quotes=quotes)
if __name__ == '__main__': unittest.main()
