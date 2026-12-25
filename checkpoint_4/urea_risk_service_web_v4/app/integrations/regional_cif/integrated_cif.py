"""CP4 extension: regional CIF = Lisa's FOB forecast × estimated regional multiplier.

Pre-cutoff selection and calibration, frozen-fit final holdout, separate live refit.
H4 is an explicitly separate extension using Lisa H3 model architecture/settings;
necessary because December issue date has only November complete market observations.
Use the team's exact price_service model definitions. Do not mix the postcutoff
cache into the original CP4 evaluation or interpret vintage-revised data as
archived original publication dates.
"""
from pathlib import Path
import argparse
import importlib.util
import json
import numpy as np
import pandas as pd
from sklearn.metrics import mean_squared_error, mean_absolute_error
try:
    from . import cif_model as cm
except ImportError:
    import cif_model as cm

ROOT=Path(__file__).resolve().parent
REPORTS=ROOT/'reports/refresh'
DATA=ROOT/'data'
CUTOFF=pd.Period('2023-09','M')
HORIZONS=(1,2,3,4)
METHODS=('ratio_persistence','ridge_spread','ridge_spread_logistics')
SELECTION=('2019-01','2020-06')
CALIBRATION=('2021-01','2021-09')
VALIDATION=('2022-01','2023-06')

def load_lisa(path=None):
    """Import Lisa's actual team source, without modifying her directory."""
    if path is None:
        path=ROOT.parent/'elizaveta_price_service/price_service.py'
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

def predict_origin(panel,lisa,p,t,*,chosen=None,fit_cutoff=None,tables=None,actual_only=False):
    t=pd.Period(t,'M')
    fit_end=min(t-2,pd.Period(fit_cutoff,'M')) if fit_cutoff is not None else t-2
    pr,tab,q=tables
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

def evaluate_origins(panel,lisa,p,start,end,*,chosen=None,fit_cutoff=None,tables=None,target_start=None,target_end=None):
    parts=[]
    for t in pd.period_range(start,end,freq='M'):
        out=predict_origin(panel,lisa,p,t,chosen=chosen,fit_cutoff=fit_cutoff,tables=tables,actual_only=True)
        if out.empty:continue
        if target_start is not None:out=out[out.target_month>=pd.Period(target_start,'M')]
        if target_end is not None:out=out[out.target_month<=pd.Period(target_end,'M')]
        if not out.empty:parts.append(out)
    if not parts:raise ValueError('No evaluable origins')
    return pd.concat(parts,ignore_index=True)

def metrics(frame,group=('horizon','method')):
    rows=[]
    for keys,g in frame.groupby(list(group)):
        if not isinstance(keys,tuple):keys=(keys,)
        naive=mean_squared_error(g.actual,g.last_price)
        mse=mean_squared_error(g.actual,g.prediction)
        rows.append(dict(zip(group,keys),n=len(g),mse=mse,naive_mse=naive,mse_ratio=mse/naive,
                         mae=mean_absolute_error(g.actual,g.prediction)))
    return pd.DataFrame(rows)

def quantiles(frame):
    e=frame.assign(log_error=np.log(frame.actual/frame.prediction))
    # Fixed calibration from pretest full-chain errors, not independent
    # multiplication of FOB and regional quantiles.
    q=e.groupby('horizon').log_error.quantile([.1,.5,.9]).unstack()
    q.columns=['q10','q50','q90']
    if set(q.index)!=set(HORIZONS) or q.isna().any().any():raise ValueError('Incomplete pretest calibration')
    return q

def apply_intervals(frame,q):
    f=frame.copy()
    for k in (10,50,90):
        f[f'p{k}']=f.prediction*np.exp(f.horizon.map(q[f'q{k}']))
    f['covered']=f.actual.between(f.p10,f.p90).where(f.actual.notna())
    return f

def run(lisa_path=None, *, phase='pretest'):
    REPORTS.mkdir(parents=True,exist_ok=True)
    lisa=load_lisa(lisa_path)
    if phase=='pretest':
        frames=input_frames();p=frames[1];panel=build_panel(frames,CUTOFF)
        tables=lisa_tables(lisa,p)
        selection=evaluate_origins(panel,lisa,p,*SELECTION,tables=tables,target_end=CUTOFF)
        met=metrics(selection)
        chosen=met.sort_values(['horizon','mse','method']).groupby('horizon').first().method.to_dict()
        cal=evaluate_origins(panel,lisa,p,*CALIBRATION,tables=tables,chosen=chosen,target_end='2021-10')
        q=quantiles(cal)
        val=apply_intervals(evaluate_origins(panel,lisa,p,*VALIDATION,tables=tables,chosen=chosen,target_end=CUTOFF),q)
        mval=metrics(val).merge(val.groupby('horizon').covered.mean().rename('coverage'),on='horizon')
        for n,f in [('selection_metrics',met),('pretest_calibration_predictions',cal),('pretest_validation_predictions',val),('pretest_validation_metrics',mval)]:
            f.to_csv(REPORTS/(n+'.csv'),index=False)
        q.to_csv(REPORTS/'pretest_quantiles.csv')
        # Freeze final intervals using pretest error history known before the
        # earliest test origin (Jun 2023): target <= Apr 2023.
        final_cal=pd.concat([cal,val[val.target_month<=pd.Period('2023-04','M')]],ignore_index=True)
        quantiles(final_cal).to_csv(REPORTS/'final_pretest_quantiles.csv')
        (REPORTS/'frozen_selection.json').write_text(json.dumps({str(k):v for k,v in chosen.items()},indent=2))
        print('Frozen models:',chosen,flush=True);print(mval.to_string(index=False),flush=True)
        return
    chosen={int(k):v for k,v in json.loads((REPORTS/'frozen_selection.json').read_text()).items()}
    q=pd.read_csv(REPORTS/'final_pretest_quantiles.csv',index_col=0)
    frames=input_frames(posttest=True);p=frames[1];limit=p.index.max()
    panel=build_panel(frames,limit)
    tables=lisa_tables(lisa,p)
    if phase=='test':
        # No model or parameter is trained on any post-cutoff target for this evaluation.
        test=apply_intervals(evaluate_origins(panel,lisa,p,'2023-06',limit,tables=tables,chosen=chosen,
                                             fit_cutoff=CUTOFF,target_start=CUTOFF+1,target_end=limit-2),q)
        met=metrics(test).merge(test.groupby('horizon').covered.mean().rename('coverage'),on='horizon')
        test.to_csv(REPORTS/'final_test_predictions.csv',index=False)
        met.to_csv(REPORTS/'final_test_metrics.csv',index=False)
        print(met.to_string(index=False),flush=True)
    elif phase=='live':
        if not (REPORTS/'final_test_metrics.csv').is_file():raise ValueError('Run the final test before refitting.')
        live=apply_intervals(predict_origin(panel,lisa,p,limit,tables=tables,chosen=chosen),q)
        if live.empty:raise ValueError('No eligible fresh CIF routes')
        live=live.rename(columns={'prediction':'point_cif'})
        # Do not publish future actual/coverage fields. Interval remains fixed pretest.
        live.drop(columns=['actual','covered'],errors='ignore').to_csv(REPORTS/'live_cif_forecast.csv',index=False)
        print('Latest observation month:',limit,'routes:',live.route.nunique(),flush=True)
        print(live[['route','horizon','target_month','point_cif','p10','p50','p90']].head(9).to_string(index=False),flush=True)
    else:raise ValueError(phase)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--lisa-path',type=Path)
    p.add_argument('--phase',choices=['pretest','test','live'],default='pretest')
    a=p.parse_args();run(a.lisa_path,phase=a.phase)
