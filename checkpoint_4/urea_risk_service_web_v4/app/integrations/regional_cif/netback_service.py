"""Integration entry point for CP4. All prices/costs USD per metric tonne.

Frozen historical model through September 2023 plus optional updated CIF/FOB snapshot.
External forecasts may still be supplied with a declared basis.
"""
from functools import lru_cache
from pathlib import Path
from numbers import Integral
import pandas as pd
try:
    from . import logistics_service as ls, cif_model as cm, adaptive_intervals as ai
except ImportError:
    import logistics_service as ls
    import cif_model as cm
    import adaptive_intervals as ai

ROOT=Path(__file__).resolve().parent
COUNTRIES={'QA':'Qatar','SA':'Saudi Arabia','OM':'Oman','EG':'Egypt','RU':'Russia',
           'BR':'Brazil','IN':'India','US':'USA','AU':'Australia','BE':'Belgium','TH':'Thailand'}

def _iso(t):
    return pd.Period(t,'M').start_time.date().isoformat()

def supported_routes():
    """Country pair + representative port pair. Not all physical trade routes."""
    r=ls.freight.load_routes().query("scenario=='normal'").copy()
    for col in ['origin','dest']:
        r[col+'_country']=r[col].str.extract(r'\(([A-Z]{2})\)$')[0].map(COUNTRIES)
    return r[['origin_country','dest_country','origin','dest','distance_nm','via_hormuz','via_suez','via_bab_el_mandeb']].to_dict('records')

def resolve_route(origin,destination):
    pairs=[r for r in supported_routes() if origin in (r['origin'],r['origin_country']) and destination in (r['dest'],r['dest_country'])]
    if len(pairs)!=1: raise KeyError(f'Unsupported country/port pair: {origin} -> {destination}')
    return pairs[0]

@lru_cache(maxsize=3)
def _regional_snapshot(as_of):
    t=pd.Period(as_of,'M')
    if not pd.Period('2022-01','M')<=t<=cm.LIMIT:
        raise ValueError('Regional CIF data unavailable outside the pretest 2022-01..2023-09 window. Supply external prices explicitly.')
    if t==cm.LIMIT:
        return ai.month_columns(pd.read_csv(ROOT/'reports/adaptive_demo_forecast.csv'))
    history=ai.month_columns(pd.read_csv(ROOT/'reports/interval_residual_history.csv'))
    chosen=pd.read_csv(ROOT/'reports/selected_models.csv').set_index('horizon').model.to_dict()
    return ai.forecast_at(cm.features(),history,chosen,t)

def live_snapshot():
    path=ROOT/'reports/refresh/live_cif_forecast.csv'
    if not path.is_file():
        raise ValueError('Updated forecast not generated; run integrated_cif.py first.')
    p=pd.read_csv(path)
    if p.empty or p.as_of.nunique()!=1:
        raise ValueError('Invalid operational snapshot')
    return p

def _live_regional_cif(route,t):
    p=live_snapshot()
    if pd.Period(p.as_of.iloc[0],'M')!=t:
        raise ValueError('Updated CIF forecast is available only for its last verified observation month.')
    p=p[(p.origin==route['origin'])&(p.dest==route['dest'])&p.horizon.le(3)].sort_values('horizon')
    if len(p)!=3:
        raise ValueError('Insufficient fresh CIF history for this route.')
    return [dict(as_of=_iso(r.as_of),target_month=_iso(r.target_month),horizon=int(r.horizon),
                 p10=float(r.p10),p50=float(r.p50),p90=float(r.p90),point_cif=float(r.point_cif),
                 model=r.method,last_cif_month=_iso(r.last_month),
                 spread_multiplier=float(r.spread_multiplier),lisa_fob_p10=float(r.foB_p10),
                 lisa_fob_p50=float(r.foB_p50),lisa_fob_p90=float(r.foB_p90),
                 lisa_model=r.lisa_model,fit_target_end=r.fit_target_end)
            for r in p.itertuples(index=False)]

def regional_cif(origin,destination,as_of):
    route=resolve_route(origin,destination)
    t=pd.Period(as_of,'M')
    if t>cm.LIMIT:return _live_regional_cif(route,t)
    p=_regional_snapshot(str(pd.Period(as_of,'M')))
    p=p[(p.origin==route['origin'])&(p.dest==route['dest'])].sort_values('horizon')
    if len(p)!=3: raise ValueError('Insufficient fresh CIF history for this route; use explicitly supplied external forecast')
    return [dict(as_of=_iso(r.as_of),target_month=_iso(r.target_month),horizon=int(r.horizon),
                 p10=float(r.p10),p50=float(r.p50),p90=float(r.p90),point_cif=float(r.point_cif),
                 model=r.model,last_cif_month=_iso(r.last_month),
                 calibration_months=int(r.calibration_months),
                 latest_calibration_target=_iso(r.latest_calibration_target))
            for r in p.itertuples(index=False)]

def _external_prices(rows,t):
    result=[]
    if not isinstance(rows,(list,tuple)) or len(rows)!=3:raise ValueError('Supply exactly three external price rows (horizons 1,2,3)')
    seen=set()
    for r in rows:
        if not isinstance(r,dict) or not {'horizon','as_of','target_month','p10','p50','p90'}<=r.keys():
            raise ValueError('Incomplete external price row')
        h=r['horizon']
        if isinstance(h,bool) or not isinstance(h,Integral) or h not in (1,2,3) or h in seen:raise ValueError('Invalid/duplicate horizon')
        h=int(h)
        if pd.Period(r['as_of'],'M')!=t or pd.Period(r['target_month'],'M')!=t+h:raise ValueError('Inconsistent forecast month')
        seen.add(h)
        # Reuses price validation: finite, nonnegative, ordered.
        ls.netback(basis='FOB',p10=r['p10'],p50=r['p50'],p90=r['p90'])
        result.append(dict(as_of=_iso(t),target_month=_iso(t+h),horizon=int(h),
                           **{f'p{k}':float(r[f'p{k}']) for k in (10,50,90)}))
    return sorted(result,key=lambda r:r['horizon'])

def forecast_netback(origin, destination, as_of, *,
                     external_prices=None, price_basis=None, price_source=None,
                     scenario='normal', bdi=None, brent_usd_bbl=None,
                     war_gulf_pct=None, war_red_sea_pct=None, extra_wait_days=0,
                     hormuz_closed=False, cargo_insurance_usd_t=None,
                     inland_cost_usd_t=None, production_variable_cost_usd_t=None):
    """JSON-compatible result for the team's FastAPI adapter.

    If external_prices is omitted, use independent regional CIF ML.
    External source/basis is required; external FOB is not transformed into CIF.
    Freight is scenario-based and frozen across all three forecast horizons.
    inland_cost = cost between plant and export port not included in quote.
    production_variable_cost = separately provided cost; do not include freight/inland again.
    """
    t=pd.Period(as_of,'M')
    if pd.isna(t):raise ValueError('as_of must be a valid month')
    if type(hormuz_closed) is not bool:raise ValueError('hormuz_closed must be boolean')
    route=resolve_route(origin,destination)
    if external_prices is None:
        if price_basis not in (None,'CIF') or price_source is not None:
            raise ValueError('Internal model has CIF basis and fixed source')
        prices=regional_cif(origin,destination,t)
        basis='CIF'
        if t>cm.LIMIT:
            source='Lisa FOB forecast × estimated regional CIF/FOB multiplier'
            interval_method='Frozen pretest compound forecast errors; see final test coverage'
        else:
            source='UN Comtrade regional unit-value ML (pretest only)'
            interval_method='adaptive empirical P10/P50/P90; crisis coverage below 80% on h2/h3'
    else:
        if price_basis not in ('FOB','CIF') or not isinstance(price_source,str) or not price_source.strip():
            raise ValueError('External price basis and source are required')
        prices=_external_prices(external_prices,t)
        basis=price_basis; source=price_source
        interval_method='External scenarios; calibration not validated here'
    if (bdi is None)!=(brent_usd_bbl is None):raise ValueError('Supply both BDI and Brent or neither')
    if bdi is None:
        market=ls.updated_market_inputs(_iso(t)) if external_prices is None and t>cm.LIMIT else ls.market_inputs(_iso(t))
        bdi=market['bdi'];brent_usd_bbl=market['brent_usd_bbl']
        market.setdefault('source','last common observed month; assumed published by forecast issue')
    else:
        market=dict(market_month=None,bdi=ls._number(bdi,'bdi',positive=True),brent_usd_bbl=ls._number(brent_usd_bbl,'brent_usd_bbl',positive=True),
                    stale_months=None,source='user-supplied scenario inputs')
    if inland_cost_usd_t is not None:inland_cost_usd_t=ls._number(inland_cost_usd_t,'inland_cost_usd_t')
    if production_variable_cost_usd_t is not None:
        production_variable_cost_usd_t=ls._number(production_variable_cost_usd_t,'production_variable_cost_usd_t')
        if inland_cost_usd_t is None:raise ValueError('For plant margin explicitly supply inland cost (zero allowed)')
    quote=ls.quote_route(route['origin'],route['dest'],bdi=bdi,brent_usd_bbl=brent_usd_bbl,
                         scenario=scenario,war_gulf_pct=war_gulf_pct,war_red_sea_pct=war_red_sea_pct,
                         extra_wait_days=extra_wait_days,hormuz_closed=hormuz_closed,
                         cargo_insurance_usd_t=cargo_insurance_usd_t)
    quote['assumptions']=dict(bdi=float(bdi),brent_usd_bbl=float(brent_usd_bbl),
                              war_gulf_pct=None if war_gulf_pct is None else float(war_gulf_pct),
                              war_red_sea_pct=None if war_red_sea_pct is None else float(war_red_sea_pct),
                              extra_wait_days=float(extra_wait_days),hormuz_closed=bool(hormuz_closed),
                              cargo_insurance_usd_t=None if cargo_insurance_usd_t is None else float(cargo_insurance_usd_t))
    warnings=list(quote['warnings'])
    warnings.extend(['Country-level customs unit values mapped to representative ports for CIF ML.',
                     'Freight is a fixed scenario, not a forecast of freight or its uncertainty.',
                     'The CIF forecast itself is not conditioned on route disruptions.',
                     'Marine netback is an export-port equivalent, not verified factory-gate revenue.'])
    if market.get('stale_months',0): warnings.append('Market snapshot is stale; supply current scenario BDI and Brent if available.')
    if basis=='FOB':warnings.append('FOB proxy: no ocean freight is deducted; global FOB is not a plant-specific realized price.')
    if inland_cost_usd_t is None: warnings.append('Factory-gate netback and margin omitted: inland cost not supplied.')
    result=[]
    for r in prices:
        row=dict(**r,price_basis=basis,status=quote['status'])
        if quote['status']=='blocked':
            row.update(applied_delivery_usd_t=None,marine_netback=None,plant_netback=None,plant_margin=None,
                       point_marine_netback=None,point_plant_netback=None,point_plant_margin=None)
        else:
            cost=quote['delivery_usd_t'] if basis=='CIF' else 0.
            n=ls.netback(basis=basis,p10=r['p10'],p50=r['p50'],p90=r['p90'],delivery_usd_t=cost)
            nb={f'p{k}':n[f'p{k}_usd_t'] for k in (10,50,90)}
            plant=None if inland_cost_usd_t is None else {k:v-inland_cost_usd_t for k,v in nb.items()}
            margin=None if production_variable_cost_usd_t is None else {k:v-production_variable_cost_usd_t for k,v in plant.items()}
            point_marine=r['point_cif']-cost if 'point_cif' in r else None
            point_plant=point_marine-inland_cost_usd_t if point_marine is not None and inland_cost_usd_t is not None else None
            point_margin=point_plant-production_variable_cost_usd_t if point_plant is not None and production_variable_cost_usd_t is not None else None
            row.update(applied_delivery_usd_t=cost,marine_netback=nb,plant_netback=plant,plant_margin=margin,
                       point_marine_netback=point_marine,point_plant_netback=point_plant,point_plant_margin=point_margin)
        result.append(row)
    return dict(as_of=_iso(t),route=route,scenario=scenario,unit='USD/metric tonne',
                price_source=source,interval_method=interval_method,market=market,quote=quote,
                inland_cost_usd_t=inland_cost_usd_t,production_variable_cost_usd_t=production_variable_cost_usd_t,
                warnings=warnings,forecasts=result)
