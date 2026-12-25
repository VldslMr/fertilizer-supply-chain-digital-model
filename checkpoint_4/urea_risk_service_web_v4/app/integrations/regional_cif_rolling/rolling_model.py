"""Separate adaptation of Aleksandr's integrated_cif.py (commit ed584ef8).
Rolling four-month forecasts. Source code/data under regional_cif remain untouched.
"""
from pathlib import Path
import argparse
import importlib.util
import json
import numpy as np
import pandas as pd
from sklearn.metrics import mean_squared_error, mean_absolute_error
try:
    from ..regional_cif import cif_model as cm
except ImportError:
    import cif_model as cm

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'regional_cif'
REPORTS=ROOT/'reports'
DATA=SOURCE/'data'
FROZEN=SOURCE/'reports/refresh'
CUTOFF=pd.Period('2023-09','M')
HORIZONS=(1,2,3,4)
METHODS=('ratio_persistence','ridge_spread','ridge_spread_logistics')
SELECTION=('2019-01','2020-06')
CALIBRATION=('2021-01','2021-09')
VALIDATION=('2022-01','2023-06')

def load_lisa(path=None):
    """Import Lisa's actual team source, without modifying her directory."""
    if path is None:
        path=ROOT.parent/'price/price_service.py'
    path=Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError('Lisa price_service.py is required; run inside the project or use --lisa-path.')
    spec=importlib.util.spec_from_file_location('cp4_lisa_price_service',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def input_frames(*, posttest=False):
    """The frozen and post-cutoff input paths are distinct."""
    pre=pd.read_csv(DATA/'cif_download/route_cif_pretest.csv',parse_dates=['date'])
    if posttest:
        staged=DATA/'cif_refresh/route_cif_posttest.csv'
        meta=json.loads((staged.parent/'download_status.json').read_text())
        if not meta['all_downloaded']:
            raise ValueError('Post-cutoff cache is incomplete. Resume downloader before test.')
        later=pd.read_csv(staged,parse_dates=['date'])
        if later.date.min().to_period('M')<=CUTOFF or pre.date.max()>=later.date.min():
            raise ValueError('Post-cutoff cache overlaps frozen data')
        d=pd.concat([pre,later],ignore_index=True)
        p=cm.month_index(pd.read_csv(DATA/'market_refresh/prices_2009_monthly_updated.csv'))
        w=cm.month_index(pd.read_csv(DATA/'market_refresh/transport_features_updated.csv'))
    else:
        d=pre
        p=cm.month_index(pd.read_csv(DATA/'market/prices_2009_monthly.csv'))
        p=p.loc[:CUTOFF]
        w=cm.month_index(pd.read_csv(DATA/'market/transport_features_pretest.csv')).loc[:CUTOFF]
    d['date']=d.date.dt.to_period('M')
    if d.duplicated(['date','origin','dest']).any():
        raise ValueError('Duplicated route month')
    d['valid']=d.cif_usd_t.gt(0)&np.isfinite(d.cif_usd_t)&d.tonnes.ge(100)
    b=cm.month_index(pd.read_csv(DATA/'market/transport_cost_monthly.csv'))[['bdi_avg']]
    if not posttest:b=b.loc[:CUTOFF]
    p=p.join(b)
    # No made-up BDI observations: carry the latest known value forward at most
    # 2 months as a stale FEATURE, and retain the actual source month.
    p['bdi_source_month']=pd.Series(p.index,index=p.index).where(p.bdi_avg.notna()).ffill(limit=2)
    p['bdi_avg']=p.bdi_avg.ffill(limit=2)
    return d,p,w

def build_panel(frames, limit):
    d,p,w=frames
    panel=cm.features((d,p,w),limit=limit,horizons=HORIZONS)
    panel['target_foB']=panel.target_month.map(p.urea)
    # Real target FOB is used ONLY to construct a training/evaluation outcome.
    # At inference the predicted multiplier is multiplied by Lisa's forecast.
    panel['y_spread']=np.log(panel.actual/panel.target_foB)
    panel['bdi_source_month']=panel.as_of.map(p.bdi_source_month)
    return panel

def lisa_tables(lisa,p):
    prices=p.copy()
    prices.index=prices.index.to_timestamp()
    tables={h:lisa.make_table(prices,h) for h in HORIZONS}
    # Exactly the same initial calibration as Lisa's train_and_save.
    q={}
    for h in HORIZONS:
        kind,setting=lisa.MODELS[min(h,3)]
        tab=tables[h]
        inside=lisa.walk_forward(tab,h,kind,setting,first=pd.Timestamp('2014-01-01'),last=lisa.VAL_START)
        q[h]=(inside.fact-inside.forecast).quantile([.1,.5,.9]).to_numpy()
    return prices,tables,q

def lisa_price_at(lisa, prices, tables, q, t, *, fit_cutoff=None):
    """Recreate Lisa forecast with a fit cutoff for honest historical testing.

    The production model uses the same algorithms and quantiles as forecast_price.
    A historical fit never uses a target beyond the requested fit_cutoff.
    """
    t=pd.Period(t,'M')
    fit_end=min(t,pd.Period(fit_cutoff,'M')) if fit_cutoff is not None else t
    ts=t.start_time
    records=[]
    for h in HORIZONS:
        kind,setting=lisa.MODELS[min(h,3)]
        tab=tables[h]
        known=tab.loc[:(fit_end-h).start_time].dropna()
        x=tab.loc[[ts],lisa.FEATURES].to_numpy()
        if len(known)<24 or not np.isfinite(x).all():
            raise ValueError(f'Insufficient Lisa predictors at {t} for horizon {h}')
        model=lisa.make_model(kind,setting).fit(known[lisa.FEATURES].to_numpy(),known.y.to_numpy())
        change=float(model.predict(x)[0])
        vals=np.round(float(prices.loc[ts,'urea'])*(1+change+q[h]),1)
        if not np.isfinite(vals).all() or vals[0]<=0:
            raise ValueError(f'Invalid positive FOB forecast at {t}')
        records.append(dict(horizon=h,foB_p10=float(vals[0]),foB_p50=float(vals[1]),foB_p90=float(vals[2]),
                            lisa_model=kind if h<=3 else 'own_h4_extension_using_lisa_h3_settings',lisa_fit_target_end=str(fit_end)))
    return pd.DataFrame(records)

def spread_predict(method, train, frame):
    if method=='ratio_persistence':
        return np.exp(frame.last_relative.to_numpy())
    name='ridge_logistics' if method=='ridge_spread_logistics' else 'ridge'
    model=cm.estimator(name)
    model.fit(train,train.y_spread)
    return np.exp(model.predict(frame))

def predict_origin(panel,lisa,p,t,*,chosen=None,fit_cutoff=None,tables=None,actual_only=False,fob=None):
    t=pd.Period(t,'M')
    fit_end=min(t-2,pd.Period(fit_cutoff,'M')) if fit_cutoff is not None else t-2
    pr,tab,q=tables
    if fob is None:
        fob=lisa_price_at(lisa,pr,tab,q,t,fit_cutoff=fit_cutoff)
    parts=[]
    for h in HORIZONS:
        train=panel[(panel.horizon==h)&(panel.target_month<=fit_end)&panel.y_spread.notna()]
        future=panel[(panel.horizon==h)&(panel.as_of==t)].copy()
        if actual_only:future=future[future.actual.notna()]
        if len(train)<100 or future.empty:continue
        row=fob[fob.horizon==h].iloc[0].to_dict()
        for method in (METHODS if chosen is None else (chosen[h],)):
            result=future[['origin','dest','route','as_of','target_month','horizon','actual','last_month','last_price','bdi_source_month']].copy()
            result['method']=method
            result['spread_multiplier']=spread_predict(method,train,future)
            for k,v in row.items():
                if k!='horizon':result[k]=v
            result['prediction']=result.spread_multiplier*result.foB_p50
            result['fit_target_end']=str(fit_end)
            parts.append(result)
    if not parts:return pd.DataFrame()
    return pd.concat(parts,ignore_index=True)

def apply_intervals(frame,q):
    f=frame.copy()
    for k in (10,50,90):
        f[f'p{k}']=f.prediction*np.exp(f.horizon.map(q[f'q{k}']))
    f['covered']=f.actual.between(f.p10,f.p90).where(f.actual.notna())
    return f


def run(lisa_path=None):
    """Build locally with the original frozen model choice, only known targets per origin."""
    REPORTS.mkdir(exist_ok=True)
    lisa=load_lisa(lisa_path)
    chosen={int(k):v for k,v in json.loads((FROZEN/'frozen_selection.json').read_text()).items()}
    q_early=pd.read_csv(FROZEN/'pretest_quantiles.csv',index_col=0)
    q_late=pd.read_csv(FROZEN/'final_pretest_quantiles.csv',index_col=0)
    frames=input_frames(posttest=True)
    p=frames[1]
    limit=p.index.max()
    panel=build_panel(frames,limit)
    tables=lisa_tables(lisa,p)
    print('Panel prepared:',len(panel),'rows; latest market month',limit,flush=True)
    cif_rows=[]; fob_rows=[]; coverage_rows=[]
    for t in pd.period_range('2022-01',limit,freq='M'):
        fob=lisa_price_at(lisa,*tables,t)
        fob_rows.append(fob.assign(as_of=str(t),target_month=[str(t+h) for h in fob.horizon]))
        # 2021 calibration targets ended by October 2021. Final pretest calibration
        # includes actual targets through April 2023, only known from June (2-month lag).
        early=t<pd.Period('2023-06','M')
        q=q_early if early else q_late
        calibration_end='2021-10' if early else '2023-04'
        z=predict_origin(panel,lisa,p,t,tables=tables,chosen=chosen,fob=fob)
        if not z.empty:
            z=apply_intervals(z,q).rename(columns={'prediction':'point_cif'})
            z['latest_calibration_target']=calibration_end
            cif_rows.append(z)
        coverage_rows.append({'as_of':str(t),'cif_routes':z.route.nunique() if not z.empty else 0})
        if t.month in (1,6,12) or t==limit:print(t,'CIF routes:',coverage_rows[-1]['cif_routes'],flush=True)
    cif=pd.concat(cif_rows,ignore_index=True)
    fob=pd.concat(fob_rows,ignore_index=True)
    # Evaluation uses only outcomes whose assumed publication lag has passed.
    test=cif[(cif.target_month>=CUTOFF+1)&(cif.target_month<=limit-2)&cif.actual.notna()].copy()
    test['abs_error']=(test.actual-test.point_cif).abs()
    test['naive_abs_error']=(test.actual-test.last_price).abs()
    test['squared_error']=(test.actual-test.point_cif)**2
    test['naive_squared_error']=(test.actual-test.last_price)**2
    metrics=test.groupby('horizon').agg(n=('actual','size'),mae=('abs_error','mean'),naive_mae=('naive_abs_error','mean'),mse=('squared_error','mean'),naive_mse=('naive_squared_error','mean'),coverage=('covered','mean')).reset_index()
    metrics['mse_ratio']=metrics.mse/metrics.naive_mse
    metrics.to_csv(REPORTS/'rolling_evaluation.csv',index=False)
    test.to_csv(REPORTS/'rolling_evaluation_predictions.csv',index=False)
    cif.drop(columns=['actual','covered'],errors='ignore').to_csv(REPORTS/'cif_forecasts.csv',index=False)
    fob.to_csv(REPORTS/'fob_forecasts.csv',index=False)
    pd.DataFrame(coverage_rows).to_csv(REPORTS/'monthly_coverage.csv',index=False)
    print(metrics.to_string(index=False),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--lisa-path',type=Path)
    args=parser.parse_args()
    run(args.lisa_path)
