"""Chronological, volatility-scaled empirical scenario intervals.

All training/evaluation observations end in 2023-09. Selection models are frozen.
No future residuals: customs targets required <= origin minus two months.
"""
from pathlib import Path
import numpy as np
import pandas as pd
try:
    from . import cif_model as cm
except ImportError:
    import cif_model as cm

ROOT=Path(__file__).resolve().parent
REPORTS=ROOT/'reports'
WINDOW=12
FLOOR=.05
MIN_MONTHS=4

def month_columns(frame, cols=('as_of','target_month','last_month')):
    result=frame.copy()
    for col in cols:
        if col in result: result[col]=pd.PeriodIndex(result[col],freq='M')
    return result

def volatility():
    # Scale known at the issue month; no values after the holdout cutoff.
    _,p,_=cm.inputs()
    change=np.log(p.urea/p.urea.shift())
    return change.pow(2).rolling(6,min_periods=6).mean().pow(.5).clip(lower=FLOOR)

def weighted_quantile(values,weights,quantiles):
    ix=np.argsort(values)
    v=np.asarray(values)[ix];w=np.asarray(weights)[ix]
    position=(np.cumsum(w)-.5*w)/w.sum()
    return np.interp(quantiles,position,v)

def scenarios(point,history,t,h,scale):
    """Use at most 12 available origin-months; each month equal total weight."""
    t=pd.Period(t,'M')
    if t>cm.LIMIT: raise ValueError('Historical-only calibration cutoff')
    hist=history[(history.horizon==h)&(history.as_of<t)&(history.target_month<=t-2)].copy()
    origins=sorted(hist.as_of.unique())[-WINDOW:]
    hist=hist[hist.as_of.isin(origins)].dropna(subset=['scaled_error'])
    if hist.as_of.nunique()<MIN_MONTHS: raise ValueError('Insufficient past calibration months')
    weights=1/hist.groupby('as_of').scaled_error.transform('size')
    qs=weighted_quantile(hist.scaled_error,weights,[.1,.5,.9])*scale
    x=np.asarray(point,dtype=float)
    if not np.all(np.isfinite(x)&(x>0)): raise ValueError('Invalid CIF point forecast')
    return x[:,None]*np.exp(qs),int(hist.as_of.nunique()),str(hist.target_month.max())

def selected_history(panel,chosen):
    """Fill missing rolling origins (Aug-Dec 2021, Jul-Aug 2023).
    Reuse existing frozen-model rolling predictions otherwise.
    """
    raw=month_columns(pd.read_csv(REPORTS/'selected_predictions.csv'))
    history=raw[raw.split.isin(['calibration','validation'])][
        ['origin','dest','route','as_of','target_month','horizon','actual','last_month','model','prediction']].copy()
    parts=[history]
    for t in pd.period_range('2021-01',cm.LIMIT,freq='M'):
        for h,model in chosen.items():
            existing=history[(history.as_of==t)&(history.horizon==h)]
            if not existing.empty:continue
            val=panel[(panel.as_of==t)&(panel.horizon==h)&(panel.target_month<=cm.LIMIT)&panel.actual.notna()]
            if val.empty:continue
            train=panel[(panel.horizon==h)&(panel.target_month<=t-2)&panel.actual.notna()]
            q=val[['origin','dest','route','as_of','target_month','horizon','actual','last_month']].copy()
            q['model']=model;q['prediction']=cm.predict(model,train,val)
            parts.append(q)
    hist=pd.concat(parts,ignore_index=True).sort_values(['as_of','horizon','origin','dest'])
    assert not hist.duplicated(['as_of','horizon','origin','dest']).any()
    assert hist.target_month.max()<=cm.LIMIT
    hist['scale']=hist.as_of.map(volatility())
    hist['scaled_error']=np.log(hist.actual/hist.prediction)/hist.scale
    return hist

def forecast_at(panel,history,chosen,as_of):
    t=pd.Period(as_of,'M')
    if not pd.Period('2022-01','M')<=t<=cm.LIMIT:
        raise ValueError('Regional CIF supported as-of 2022-01 through 2023-09; current data unavailable')
    scale=float(volatility().loc[t])
    parts=[]
    for h,model in chosen.items():
        train=panel[(panel.horizon==h)&(panel.target_month<=t-2)&panel.actual.notna()]
        future=panel[(panel.horizon==h)&(panel.as_of==t)]
        if future.empty:continue
        point=cm.predict(model,train,future)
        q,n,last=scenarios(point,history,t,h,scale)
        out=future[['origin','dest','as_of','target_month','horizon','last_month']].copy()
        out['model']=model
        out['point_cif']=point
        out[['p10','p50','p90']]=q
        out['calibration_months']=n;out['latest_calibration_target']=last
        out['interval_method']='adaptive_empirical_volatility'
        parts.append(out)
    if not parts:raise ValueError('No eligible regional routes for this date')
    return pd.concat(parts,ignore_index=True)

def run():
    panel=cm.features()
    chosen=pd.read_csv(REPORTS/'selected_models.csv').set_index('horizon').model.to_dict()
    hist=selected_history(panel,chosen)
    hist.to_csv(REPORTS/'interval_residual_history.csv',index=False)
    fixed=month_columns(pd.read_csv(REPORTS/'selected_predictions.csv'))
    fixed=fixed[fixed.split=='validation'].copy()
    # Use only frozen, already-generated prediction at each date.
    rows=[]
    for (t,h),g in fixed.groupby(['as_of','horizon']):
        q,n,last=scenarios(g.prediction.to_numpy(),hist,t,h,float(volatility().loc[t]))
        out=g[['origin','dest','as_of','target_month','horizon','actual','prediction','p10','p50','p90']].copy()
        out=out.rename(columns={f'p{k}':f'fixed_p{k}' for k in (10,50,90)})
        out[['p10','p50','p90']]=q;out['calibration_months']=n;out['latest_calibration_target']=last
        rows.append(out)
    out=pd.concat(rows,ignore_index=True)
    out.to_csv(REPORTS/'adaptive_validation_predictions.csv',index=False)
    sums=[]
    for h,g in out.groupby('horizon'):
        for method,prefix in [('fixed','fixed_'),('adaptive','')]:
            l,m,u=[g[prefix+'p'+str(k)] for k in (10,50,90)]
            a=g.actual
            score=u-l+10*(l-a).clip(lower=0)+10*(a-u).clip(lower=0)
            sums.append(dict(horizon=h,method=method,n=len(g),coverage=a.between(l,u).mean(),
                             lower_miss=(a<l).mean(),upper_miss=(a>u).mean(),
                             mean_width_usd_t=(u-l).mean(),interval_score=score.mean(),
                             central_mae=(a-m).abs().mean(),central_mse=((a-m)**2).mean()))
    metrics=pd.DataFrame(sums)
    metrics.to_csv(REPORTS/'adaptive_interval_metrics.csv',index=False)
    demo=forecast_at(panel,hist,chosen,cm.LIMIT)
    demo.to_csv(REPORTS/'adaptive_demo_forecast.csv',index=False)
    print(metrics.to_string(index=False),flush=True)

if __name__=='__main__':run()
