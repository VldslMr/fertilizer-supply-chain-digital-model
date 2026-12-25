"""Client-facing historical CIF and four-month forward forecast.
Upstream regional_cif remains byte-for-byte unchanged. No training on requests.
"""
from datetime import timedelta
from functools import lru_cache
import math
import pandas as pd
from . import rolling_service as rs
from ..regional_cif import netback_service as ns, logistics_service as ls, freight
from ..regional_cif.current_service import _traffic

FIRST=pd.Period('2015-04','M')
LATEST=pd.Period('2026-11','M')
END=LATEST+4
_iso=ns._iso

@lru_cache(maxsize=1)
def _actuals():
    data=rs.ROOT.parent/'regional_cif/data'
    hist=pd.concat([pd.read_csv(data/'cif_download/route_cif_pretest.csv'),
                    pd.read_csv(data/'cif_refresh/route_cif_posttest.csv')],ignore_index=True)
    hist=hist[hist.netWgt.ge(100_000)&hist.cifvalue.gt(0)&hist.netWgt.notna()&hist.cifvalue.notna()].copy()
    hist['price']=hist.cifvalue/hist.netWgt*1000
    hist=hist[hist.price.map(math.isfinite)&hist.price.gt(0)]
    hist['month']=pd.to_datetime(hist.date).dt.to_period('M').astype(str)
    if hist.duplicated(['origin','dest','month']).any():raise ValueError('Duplicate historical CIF route/month')
    return {(r.origin,r.dest,r.month):r for r in hist.itertuples(index=False)}

@lru_cache(maxsize=1)
def _predictions():
    cif,fob=rs._frames()
    # Latest available old forecast for a missing historic target. Never fit on target.
    # Future targets must use exactly the latest observed market month.
    items={}
    for r in cif.sort_values('as_of').itertuples(index=False):
        if pd.Period(r.target_month,'M')>LATEST and r.as_of!=str(LATEST):continue
        items[r.origin,r.dest,r.target_month]=r
    latest_fob={r.target_month:r for r in fob[fob.as_of.eq(str(LATEST))].itertuples(index=False)}
    return items,latest_fob

def target_price(origin,dest,target,*,allow_fob=False):
    """Actual customs unit value first; a historical gap is explicitly an estimate."""
    t=pd.Period(target,'M')
    if not FIRST<=t<=END:raise ValueError('Месяц вне доступного периода: апрель 2015 — март 2027.')
    a=_actuals().get((origin,dest,str(t)))
    if a is not None and t<=LATEST:
        v=float(a.price)
        # Equality is a fixed observation, NOT a calibrated prediction interval.
        return dict(target_month=_iso(t),p10=v,p50=v,p90=v,point_cif=v,
                    source_kind='actual',price_basis='CIF',source_month=_iso(t),
                    last_cif_month=_iso(t),model='UN Comtrade: CIF value / net weight',
                    tonnes=float(a.netWgt/1000))
    p,fob=_predictions()
    r=p.get((origin,dest,str(t)))
    if r is not None:
        return dict(target_month=_iso(t),p10=float(r.p10),p50=float(r.p50),p90=float(r.p90),
                    point_cif=float(r.point_cif),price_basis='CIF',
                    source_kind='historical_estimate' if t<=LATEST else 'forecast',
                    source_month=_iso(r.as_of),last_cif_month=_iso(r.last_month),
                    latest_calibration_target=_iso(r.latest_calibration_target),
                    model=r.method+'_rolling',observation_horizon=int(r.horizon),
                    fob_model=r.lisa_model,spread_multiplier=float(r.spread_multiplier))
    if allow_fob and t>LATEST and str(t) in fob:
        r=fob[str(t)]
        return dict(target_month=_iso(t),p10=float(r.foB_p10),p50=float(r.foB_p50),
                    p90=float(r.foB_p90),point_cif=None,price_basis='FOB',
                    source_kind='fob_proxy',source_month=_iso(r.as_of),model=r.lisa_model,
                    observation_horizon=int(r.horizon))
    return dict(target_month=_iso(t),p10=None,p50=None,p90=None,point_cif=None,
                price_basis='CIF',source_kind='unavailable',source_month=None,model='Нет данных')

def risk_months(as_of,horizon_days):
    start=pd.Period(as_of,'M')+1
    end=(start.start_time.date()+timedelta(days=horizon_days-1))
    return list(pd.period_range(start,pd.Period(end,'M'),freq='M'))

def risk_prices(origin,dest,as_of,horizon_days):
    route=ns.resolve_route(origin,dest)
    rows=[]
    for h,t in enumerate(risk_months(as_of,horizon_days),1):
        row=target_price(route['origin'],route['dest'],t)
        if row['source_kind']=='unavailable':
            raise ValueError(f'Нет фактической или модельной цены CIF по маршруту на {t}. Выберите другое направление или период.')
        rows.append(dict(**row,horizon=h,as_of=_iso(as_of)))
    return rows

def coverage(as_of,horizon_days):
    if not FIRST<=pd.Period(as_of,'M')<=LATEST:return []
    months=risk_months(as_of,horizon_days)
    if months[-1]>END:return []
    return [r for r in ns.supported_routes()
            if all(target_price(r['origin'],r['dest'],t)['source_kind']!='unavailable' for t in months)]

def forecast_dated_netback(origin,destination,*,start_month=None,scenario='normal',
                           hormuz_closed=False,inland_cost_usd_t=None,production_variable_cost_usd_t=None):
    start=pd.Period(start_month or str(LATEST+1),'M')
    if pd.isna(start) or not FIRST<=start<=END:raise ValueError('Выберите месяц с апреля 2015 по март 2027.')
    route=ns.resolve_route(origin,destination)
    # Forecast period cannot exceed March 2027; never extrapolate further.
    end=min(start+3,END)
    t=min(start,LATEST)
    market=ls.updated_market_inputs(t.start_time)
    bdi=market['bdi'];brent=market['brent_usd_bbl']
    if inland_cost_usd_t is not None:inland_cost_usd_t=ls._number(inland_cost_usd_t,'inland_cost_usd_t')
    if production_variable_cost_usd_t is not None:
        production_variable_cost_usd_t=ls._number(production_variable_cost_usd_t,'production_variable_cost_usd_t')
        if inland_cost_usd_t is None:raise ValueError('Для маржи укажите расходы до порта (допустим 0).')
    quote=ls.quote_route(route['origin'],route['dest'],bdi=bdi,brent_usd_bbl=brent,scenario=scenario,
                         war_gulf_pct=8.75,war_red_sea_pct=.4,extra_wait_days=0,hormuz_closed=hormuz_closed,
                         cargo_insurance_usd_t=None)
    quote['assumptions']=dict(bdi=bdi,brent_usd_bbl=brent,war_gulf_pct=8.75,war_red_sea_pct=.4,
        extra_wait_days=0,hormuz_closed=hormuz_closed,cargo_insurance_usd_t=None)
    quote['delay_policy']='Базовое портовое ожидание; дополнительная будущая задержка не прогнозируется.'
    quote['baseline_port_wait_days']=float(freight.DEFAULTS['port_wait_days'])
    quote['delivery_days_estimated']=(quote['sea_days_one_way']+
        quote['parcel_t']/freight.DEFAULTS['load_rate']+quote['parcel_t']/freight.DEFAULTS['discharge_rate']+
        quote['baseline_port_wait_days']) if quote['status']=='estimated' else None
    rows=[]
    for h,m in enumerate(pd.period_range(start,end,freq='M'),1):
        r=target_price(route['origin'],route['dest'],m,allow_fob=True)
        r.update(horizon=h,as_of=_iso(t),status=quote['status'])
        if quote['status']=='blocked' or r['source_kind']=='unavailable':
            if r['source_kind']=='unavailable' and quote['status']!='blocked':r['status']='unavailable'
            r.update(applied_delivery_usd_t=None,marine_netback=None,plant_netback=None,plant_margin=None,
                     point_marine_netback=None,point_plant_netback=None,point_plant_margin=None)
        else:
            cost=quote['delivery_usd_t'] if r['price_basis']=='CIF' else 0.
            n=ls.netback(basis=r['price_basis'],p10=r['p10'],p50=r['p50'],p90=r['p90'],delivery_usd_t=cost)
            nb={f'p{k}':n[f'p{k}_usd_t'] for k in (10,50,90)}
            plant=None if inland_cost_usd_t is None else {k:v-inland_cost_usd_t for k,v in nb.items()}
            margin=None if production_variable_cost_usd_t is None else {k:v-production_variable_cost_usd_t for k,v in plant.items()}
            point_marine=r['point_cif']-cost if r['point_cif'] is not None else None
            point_plant=point_marine-inland_cost_usd_t if point_marine is not None and inland_cost_usd_t is not None else None
            point_margin=point_plant-production_variable_cost_usd_t if point_plant is not None and production_variable_cost_usd_t is not None else None
            r.update(applied_delivery_usd_t=cost,marine_netback=nb,plant_netback=plant,plant_margin=margin,
                     point_marine_netback=point_marine,point_plant_netback=point_plant,point_plant_margin=point_margin)
        rows.append(r)
    warnings=[
        'Фактический CIF — средняя таможенная стоимость пары стран (партии от 100 т), а не котировка конкретного завода. Исторический пропуск может оцениваться моделью, но не выдается за факт.',
        'Фрахт — сценарий, не фактическая историческая ставка. Индексы фиксированы на период расчёта; военные надбавки — справочные ориентиры июля 2026 г., отдельное страхование груза не включено.',
        'Для дат после ноября 2026 используется только прогноз на декабрь 2026 — март 2027. H4 — расширение Саши на основе H3, не исходная модель Лизы.',
        'PortWatch отражает трафик, не время ожидания. Дополнительная будущая задержка не прогнозируется.'
    ]
    if any(r['source_kind']=='fob_proxy' for r in rows):warnings.append('Для отдельных прогнозных месяцев CIF недоступен. FOB — отдельный ориентир; фрахт из FOB не вычитается.')
    if any(r['source_kind']=='unavailable' for r in rows):warnings.append('Для отдельных исторических месяцев нет достоверной CIF-цены; расчет маржи по ним пропущен.')
    return dict(as_of=_iso(t),start_month=_iso(start),effective_observation_month=_iso(t),
        forecast_end=_iso(END),route=route,scenario=scenario,unit='USD/metric tonne',
        price_source='Факт UN Comtrade / модель CIF / отдельный FOB-ориентир',
        interval_method='Фактические цены фиксированы; интервалы только для модельных значений.',
        market=market,quote=quote,inland_cost_usd_t=inland_cost_usd_t,
        production_variable_cost_usd_t=production_variable_cost_usd_t,warnings=warnings,forecasts=rows,
        traffic=_traffic(quote,t))
