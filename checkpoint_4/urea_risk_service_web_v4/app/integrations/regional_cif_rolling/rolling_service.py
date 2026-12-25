"""Independent four-month adapter derived from Aleksandr's netback/current services.
Read-only data and helpers from the original module; use precomputed rolling forecasts.
"""
from functools import lru_cache
from pathlib import Path
import math
import pandas as pd
from ..regional_cif import netback_service as ns, logistics_service as ls, freight
from ..regional_cif.current_service import _traffic

ROOT=Path(__file__).resolve().parent
REPORTS=ROOT/'reports'
HORIZONS=(1,2,3,4)
_iso=ns._iso

@lru_cache(maxsize=1)
def _frames():
    return (pd.read_csv(REPORTS/'cif_forecasts.csv',dtype={'as_of':str,'target_month':str}),
            pd.read_csv(REPORTS/'fob_forecasts.csv',dtype={'as_of':str,'target_month':str}))

def observation_months():
    return sorted(_frames()[1].as_of.unique().tolist())

def month(as_of=None):
    available=observation_months()
    t=pd.Period(available[-1] if as_of is None else as_of,'M')
    if pd.isna(t) or str(t) not in available:
        raise ValueError(f'Прогноз доступен с {available[0]} по {available[-1]}. Выберите месяц исходных данных.')
    return t

def _validate_rows(rows):
    if list(rows.horizon)!=list(HORIZONS):
        raise ValueError('Неполный набор из четырех прогнозных месяцев')
    return rows

def fob_forecasts(as_of=None):
    t=month(as_of)
    fob=_frames()[1]
    rows=_validate_rows(fob[fob.as_of.eq(str(t))].sort_values('horizon'))
    return [dict(as_of=_iso(t),target_month=_iso(r.target_month),horizon=int(r.horizon),
                 p10=float(r.foB_p10),p50=float(r.foB_p50),p90=float(r.foB_p90),
                 model_version=f'{r.lisa_model}_h{r.horizon}_rolling',
                 fob_model=r.lisa_model,observation_horizon=int(r.horizon),
                 fob_fit_target_end=_iso(r.lisa_fit_target_end))
            for r in rows.itertuples(index=False)]

def regional_cif(origin,destination,as_of=None):
    route=ns.resolve_route(origin,destination)
    t=month(as_of)
    cif=_frames()[0]
    rows=cif[cif.as_of.eq(str(t))&cif.origin.eq(route['origin'])&cif.dest.eq(route['dest'])].sort_values('horizon')
    if rows.empty:
        raise ValueError('Для выбранной пары и месяца недостаточно доступных наблюдений CIF. Укажите ручную CIF-цену или используйте мировую FOB-оценку в режиме Netback.')
    _validate_rows(rows)
    return [dict(as_of=_iso(t),target_month=_iso(r.target_month),horizon=int(r.horizon),
                 p10=float(r.p10),p50=float(r.p50),p90=float(r.p90),point_cif=float(r.point_cif),
                 model=r.method+'_rolling',last_cif_month=_iso(r.last_month),
                 spread_multiplier=float(r.spread_multiplier),lisa_fob_p10=float(r.foB_p10),
                 lisa_fob_p50=float(r.foB_p50),lisa_fob_p90=float(r.foB_p90),
                 fob_model=r.lisa_model,observation_horizon=int(r.horizon),
                 cif_fit_target_end=_iso(r.fit_target_end),fob_fit_target_end=_iso(r.lisa_fit_target_end),
                 latest_calibration_target=_iso(r.latest_calibration_target)) for r in rows.itertuples(index=False)]

def coverage_for(as_of=None):
    t=month(as_of)
    cif=_frames()[0]
    subset=cif[cif.as_of.eq(str(t))]
    eligible=set(zip(subset.origin,subset.dest))
    return [dict(**r,forecast_mode='regional_cif_from_lisa' if (r['origin'],r['dest']) in eligible else 'global_fob_proxy')
            for r in ns.supported_routes()]

def forecast_rolling_netback(origin,destination,*,as_of=None,scenario='normal',
                             hormuz_closed=False,inland_cost_usd_t=None,
                             production_variable_cost_usd_t=None):
    t=month(as_of)
    route=ns.resolve_route(origin,destination)
    # Decide by actual route coverage; never suppress unrelated data/model errors.
    eligible=any(r['origin']==route['origin'] and r['dest']==route['dest'] and
                 r['forecast_mode']=='regional_cif_from_lisa' for r in coverage_for(t))
    if eligible:
        prices=regional_cif(origin,destination,t)
        basis='CIF';mode='regional_cif_from_lisa'
        source='Lisa FOB × региональный множитель CIF/FOB (rolling)'
        interval_method='Эмпирические интервалы полной цепочки; калибровка только по известным на дату наблюдения целям.'
    else:
        prices=fob_forecasts(t)
        basis='FOB';mode='global_fob_proxy'
        source='Мировой FOB (при отсутствии регионального CIF)'
        interval_method='Интервалы FOB из методологии Лизы; H4 — отдельное расширение.'
    market=ls.updated_market_inputs(t.start_time)
    bdi=market['bdi'];brent_usd_bbl=market['brent_usd_bbl']
    if inland_cost_usd_t is not None:inland_cost_usd_t=ls._number(inland_cost_usd_t,'inland_cost_usd_t')
    if production_variable_cost_usd_t is not None:
        production_variable_cost_usd_t=ls._number(production_variable_cost_usd_t,'production_variable_cost_usd_t')
        if inland_cost_usd_t is None:raise ValueError('Для расчета маржи укажите внутренние расходы (допустим 0).')
    # Preserve the UPSTREAM engineering assumptions. For older dates these are
    # a present-day reference scenario, NOT historically observed insurance.
    war_gulf_pct=8.75;war_red_sea_pct=.4;extra_wait_days=0;cargo_insurance_usd_t=None
    quote=ls.quote_route(route['origin'],route['dest'],bdi=bdi,brent_usd_bbl=brent_usd_bbl,
                         scenario=scenario,war_gulf_pct=war_gulf_pct,war_red_sea_pct=war_red_sea_pct,
                         extra_wait_days=extra_wait_days,hormuz_closed=hormuz_closed,
                         cargo_insurance_usd_t=cargo_insurance_usd_t)
    quote['assumptions']=dict(bdi=bdi,brent_usd_bbl=brent_usd_bbl,war_gulf_pct=war_gulf_pct,
        war_red_sea_pct=war_red_sea_pct,extra_wait_days=0,hormuz_closed=hormuz_closed,cargo_insurance_usd_t=None)
    quote['delay_policy']='Базовое портовое ожидание; дополнительная будущая задержка не прогнозируется.'
    quote['baseline_port_wait_days']=float(freight.DEFAULTS['port_wait_days'])
    quote['delivery_days_estimated']=(quote['sea_days_one_way']+
        quote['parcel_t']/freight.DEFAULTS['load_rate']+
        quote['parcel_t']/freight.DEFAULTS['discharge_rate']+
        quote['baseline_port_wait_days']) if quote['status']=='estimated' else None
    warnings=[
        'Исторический прогноз — ретроспективный расчет по пересмотренным данным и условному двухмесячному лагу Comtrade, а не архивная котировка.',
        'Фрахт — сценарная инженерная оценка. BDI и Brent берутся на указанную дату или последнее доступное наблюдение и фиксируются для четырех горизонтов.',
        'Военное страхование: ориентиры июля 2026 г. (залив 8.75%, Красное море 0.4%, только применимые проливы), не ставки на историческую дату. Отдельное страхование груза не включено.',
        'H4 — отдельное расширение на основе архитектуры и параметров H3 Лизы, а не ее исходная модель. Точность H4 ограничена.',
        'PortWatch отражает трафик, а не длительность ожидания; дополнительная очередь не моделируется.',
        'CIF — средняя таможенная стоимость пары стран, а не конкретная цена завода. Закрытие пролива влияет на расчет доставки, не на прогноз самой цены.'
    ]
    if basis=='FOB':warnings.append('Недостаточно свежих наблюдений CIF: мировой FOB proxy не является CIF; морской фрахт не вычитается.')
    if market.get('stale_months',0):warnings.append('Часть рыночных индексов устарела; даты приведены отдельно.')
    if inland_cost_usd_t is None:warnings.append('Netback завода и маржа не рассчитаны без внутренних расходов.')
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

    return dict(as_of=_iso(t),request_month=_iso(t),effective_observation_month=_iso(t),
                forecast_mode=mode,route=route,scenario=scenario,unit='USD/metric tonne',
                price_source=source,interval_method=interval_method,market=market,quote=quote,
                inland_cost_usd_t=inland_cost_usd_t,production_variable_cost_usd_t=production_variable_cost_usd_t,
                warnings=warnings,forecasts=result,traffic=_traffic(quote,t))
