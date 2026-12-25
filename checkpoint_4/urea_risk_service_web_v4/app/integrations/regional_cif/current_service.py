"""Client-facing current forecast. No manual guessed future delay required.

The latest completed observation month is shown explicitly. A Dec 2026 issue
uses Nov 2026 observed market data; Jan/Feb use Lisa H2/H3, and Mar uses
a separately validated H4 extension (not Lisa's original model).
Existing analytical endpoints stay intact.
"""
import math
from pathlib import Path
import pandas as pd
try:
    from . import netback_service as ns, logistics_service as ls, freight
except ImportError:
    import netback_service as ns
    import logistics_service as ls
    import freight

ROOT=Path(__file__).resolve().parent

def _traffic(route,t):
    w=pd.read_csv(ROOT/'data/market_refresh/transport_features_updated.csv',parse_dates=['date'])
    w=w[w.date<=t.start_time].sort_values('date')
    out={}
    for flag,name in [('via_hormuz','hormuz'),('via_bab_el_mandeb','bab_el_mandeb')]:
        if not route[flag]:continue
        col=name+'_n_dry_bulk_mean';cv=name+'_coverage_share'
        g=w[w[cv].ge(.9)&w[col].notna()]
        if g.empty:out[name]={'month':None,'daily_dry_bulk_mean':None};continue
        r=g.iloc[-1]
        out[name]={'month':r.date.date().isoformat(),'daily_dry_bulk_mean':float(r[col]),
                   'coverage':float(r[cv])}
    return out

def forecast_current_netback(origin,destination,*,request_month=None,scenario='normal',
                             hormuz_closed=False,inland_cost_usd_t=None,
                             production_variable_cost_usd_t=None):
    """Current calculation using latest precomputed regional/FOB forecast.

    Automatic baseline: 3 days waiting already in the physical calculator;
    extra future waiting excluded because no labelled delay data were collected.
    War risk assumptions use July 2026 reference midpoints, not actual quotes.
    """
    snapshot=ns.live_snapshot()
    t=pd.Period(snapshot.as_of.iloc[0],'M')
    request=t+1 if request_month is None else pd.Period(request_month,'M')
    if request not in (t,t+1):
        raise ValueError(f'Current snapshot uses {t}; refresh requested for {request}.')
    route=ns.resolve_route(origin,destination)
    market=ls.updated_market_inputs(t.start_time)
    # No user's estimate of future waiting needed. Do not equate traffic with waiting.
    kwargs=dict(scenario=scenario,bdi=market['bdi'],brent_usd_bbl=market['brent_usd_bbl'],
                war_gulf_pct=8.75,war_red_sea_pct=.4,extra_wait_days=0,hormuz_closed=hormuz_closed,
                inland_cost_usd_t=inland_cost_usd_t,production_variable_cost_usd_t=production_variable_cost_usd_t)
    lag=request.ordinal-t.ordinal
    leads=[h+lag for h in (1,2,3)]
    match=snapshot[(snapshot.origin==route['origin'])&(snapshot.dest==route['dest'])&snapshot.horizon.isin(leads)].sort_values('horizon')
    if len(match)==3:
        rows=[dict(as_of=str(request),target_month=str(pd.Period(r.target_month,'M')),horizon=int(r.horizon)-lag,
                   p10=float(r.p10),p50=float(r.p50),p90=float(r.p90)) for r in match.itertuples(index=False)]
        result=ns.forecast_netback(origin,destination,str(request),external_prices=rows,price_basis='CIF',
                                  price_source='Lisa FOB × regional CIF/FOB spread model (+ separate h4 extension if needed)',**kwargs)
        mode='regional_cif_from_lisa'
        result['interval_method']='Empirical full-chain error quantiles frozen before final test; not joint freight uncertainty.'
        for row,r in zip(result['forecasts'],match.itertuples(index=False)):
            row.update(point_cif=float(r.point_cif),spread_multiplier=float(r.spread_multiplier),
                       lisa_fob_p10=float(r.foB_p10),lisa_fob_p50=float(r.foB_p50),lisa_fob_p90=float(r.foB_p90),
                       fob_model=r.lisa_model,observation_horizon=int(r.horizon),
                       last_cif_month=ns._iso(r.last_month))
            if row['status']!='blocked':
                point_marine=row['point_cif']-row['applied_delivery_usd_t']
                row['point_marine_netback']=point_marine
                if inland_cost_usd_t is not None:
                    row['point_plant_netback']=point_marine-float(inland_cost_usd_t)
                    if production_variable_cost_usd_t is not None:
                        row['point_plant_margin']=row['point_plant_netback']-float(production_variable_cost_usd_t)
    else:
        fob=snapshot[snapshot.horizon.isin(leads)].sort_values('horizon').drop_duplicates('horizon')
        rows=[dict(as_of=str(request),target_month=str(pd.Period(r.target_month,'M')),horizon=int(r.horizon)-lag,
                   p10=float(r.foB_p10),p50=float(r.foB_p50),p90=float(r.foB_p90))
              for r in fob.itertuples(index=False)]
        result=ns.forecast_netback(origin,destination,str(request),external_prices=rows,price_basis='FOB',
                                  price_source='Lisa global FOB (+ separately validated h4 extension); route CIF unavailable',**kwargs)
        mode='global_fob_proxy'
        for row,r in zip(result['forecasts'],fob.itertuples(index=False)):
            row.update(fob_model=r.lisa_model,observation_horizon=int(r.horizon))
        result['warnings'].append('Insufficient fresh bilateral CIF observations; using global FOB proxy, not a regional CIF price.')
    result['market']=market
    result.update(request_month=ns._iso(request),effective_observation_month=ns._iso(t),
                  forecast_mode=mode,traffic=_traffic(result['quote'],t))
    quote=result['quote']
    quote['delay_policy']='Baseline physical port waiting; no extra future delay is forecast or collected from client.'
    quote['baseline_port_wait_days']=float(freight.DEFAULTS['port_wait_days'])
    if quote['status']=='estimated':
        quote['delivery_days_estimated']=quote['sea_days_one_way']+quote['parcel_t']/freight.DEFAULTS['load_rate']+quote['parcel_t']/freight.DEFAULTS['discharge_rate']+quote['baseline_port_wait_days']
    else:quote['delivery_days_estimated']=None
    result['warnings'].extend([
        'Request month and actual observation month are distinct; forecast lead is reported from both. H4 uses our separately tested Lisa-style RF extension, not her original H1–H3 model.',
        'War hull risk uses July 2026 benchmark midpoints (Gulf 8.75%, Red Sea 0.4%, only on relevant passages). Not current insurance quotes; separate cargo insurance omitted.',
        'PortWatch traffic is not observed port delay. Additional future queueing is excluded; baseline port waiting is an engineering assumption.',
        f"Cost inputs: BDI {market['bdi_month']}, Brent {market['brent_month']}; held fixed across horizons."
    ])
    return result
