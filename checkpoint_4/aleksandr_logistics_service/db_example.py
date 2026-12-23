"""Example of initializing a LOCAL SQLite database and storing an API response.
Not connected to, or a migration for, the team's production database.
"""
from pathlib import Path
import argparse
import json
import sqlite3
import uuid
import pandas as pd
import numpy as np
try:
    from .netback_service import forecast_netback, supported_routes
    from .freight import load_routes
except ImportError:
    from netback_service import forecast_netback, supported_routes
    from freight import load_routes

ROOT=Path(__file__).resolve().parent

def route_id(origin,dest):
    return origin.rsplit('(',1)[1][:-1]+'-'+dest.rsplit('(',1)[1][:-1]

def nullable(x):
    return None if pd.isna(x) else float(x)

def init_db(db):
    db.executescript((ROOT/'schema.sql').read_text(encoding='utf-8'))
    with db:
        db.executemany('INSERT OR IGNORE INTO logistics_route VALUES (?,?,?,?,?)',[
            (route_id(r['origin'],r['dest']),r['origin_country'],r['dest_country'],r['origin'],r['dest'])
            for r in supported_routes()])
        db.executemany('INSERT OR IGNORE INTO logistics_route_variant VALUES (?,?,?,?,?,?)',[
            (route_id(r.origin,r.dest),r.scenario,float(r.distance_nm),int(r.via_hormuz),
             int(r.via_suez),int(r.via_bab_el_mandeb)) for r in load_routes().itertuples(index=False)])
        d=pd.read_csv(ROOT/'data/cif_download/route_cif_pretest.csv')
        if (d.date>'2023-09-01').any():raise ValueError('Holdout found in study observations')
        db.executemany('INSERT OR IGNORE INTO regional_cif_observation VALUES (?,?,?,?,?,?)',[
            (route_id(r.origin,r.dest),r.date,nullable(r.tonnes),nullable(r.cif_usd_t),
             int(np.isfinite(r.cif_usd_t) and r.cif_usd_t>0 and r.tonnes>=100),'UN Comtrade')
            for r in d.itertuples(index=False)])
        b=pd.read_csv(ROOT/'data/market/transport_cost_monthly.csv')[['date','bdi_avg']]
        br=pd.read_csv(ROOT/'data/market/brent_monthly.csv')
        observed=b.merge(br,on='date',validate='one_to_one').dropna()
        # Operational market snapshots may extend after cutoff; these are not labels
        # and are not used in training or validation after 2023-09.
        db.executemany('INSERT OR IGNORE INTO logistics_market_observation VALUES (?,?,?)',
                       [(r.date,float(r.bdi_avg),float(r.brent)) for r in observed.itertuples(index=False)])

def store_result(db,result,plant_id=None,run_id=None):
    """Persist one already calculated result (all 3 horizons), atomically."""
    run_id=run_id or str(uuid.uuid4())
    r=result['route'];m=result['market'];q=result['quote'];rows=result['forecasts']
    if sorted(x['horizon'] for x in rows)!=[1,2,3]:raise ValueError('Three unique horizons required')
    if len({x['price_basis'] for x in rows})!=1:raise ValueError('Inconsistent price basis')
    def three(x,key):
        return [None]*3 if x[key] is None else [x[key][k] for k in ('p10','p50','p90')]
    with db:
        db.execute('INSERT INTO logistics_forecast_run VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (run_id,route_id(r['origin'],r['dest']),result['scenario'],result['as_of'],rows[0]['price_basis'],
                    result['price_source'],result['interval_method'],plant_id,m['market_month'],m['bdi'],
                    m['brent_usd_bbl'],result['inland_cost_usd_t'],result['production_variable_cost_usd_t']))
        db.execute('INSERT INTO logistics_quote VALUES (?,?,?,?,?,?)',
                   (run_id,q['status'],q['delivery_usd_t'],q['sea_days_one_way'],q['round_trip_days'],
                    json.dumps(q,allow_nan=False,ensure_ascii=False)))
        for x in rows:
            h=x['horizon']
            db.execute('INSERT INTO logistics_price_forecast VALUES (?,?,?,?,?,?,?)',
                       (run_id,h,x['target_month'],x['p10'],x['p50'],x['p90'],x.get('point_cif')))
            db.execute('INSERT INTO logistics_netback_forecast VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (run_id,h,x['applied_delivery_usd_t'],*three(x,'marine_netback'),x.get('point_marine_netback'),
                        *three(x,'plant_netback'),*three(x,'plant_margin'),x.get('point_plant_netback'),x.get('point_plant_margin')))
    return run_id

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--db',default=':memory:',help='New LOCAL database path; default memory')
    a=p.parse_args()
    with sqlite3.connect(a.db) as db:
        init_db(db)
        result=forecast_netback('Saudi Arabia','India','2023-09',war_gulf_pct=.1,cargo_insurance_usd_t=1)
        key=store_result(db,result)
        print(db.execute('SELECT horizon,marine_p50,point_marine FROM logistics_netback_forecast WHERE run_id=? ORDER BY horizon',(key,)).fetchall())
