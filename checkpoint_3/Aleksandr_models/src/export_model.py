"""Pre-test rolling-origin validation, monthly urea export (HS 310210)."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
CUTOFF = pd.Timestamp('2023-10-01')
GCC = {48:'Bahrain',414:'Kuwait',512:'Oman',634:'Qatar',682:'Saudi Arabia',784:'United Arab Emirates'}
CAL = pd.date_range('2010-01-01','2023-09-01',freq='MS')
ROUTES=['hormuz_n_dry_bulk_mean','bab_el_mandeb_n_dry_bulk_mean']
BASE=['last_known','mean3_known']
FULL=BASE+['hormuz_change','bab_change']

def load_transport(path=ROOT/'data/raw/transport_features_pretest.csv'):
    x=pd.read_csv(path,parse_dates=['date']); x=x.loc[x.date<CUTOFF].copy()
    if x.date.duplicated().any(): raise ValueError('Duplicate transport months')
    if not x.date.dt.is_month_start.all(): raise ValueError('Transport date must be month start')
    x=x.set_index('date').reindex(CAL)
    for route,col in zip(['hormuz','bab_el_mandeb'],ROUTES):
        cov=route+'_coverage_share'; x.loc[x[cov]<1-1e-8,col]=np.nan
        x.loc[x[col]<0,col]=np.nan
    return x

def load_trade(path, countries):
    """Accept previous downloader or Liza's raw monthly trade CSV; no missing-to-zero."""
    d=pd.read_csv(path).rename(columns={'reporterCode':'reporter_code','flowCode':'flow'})
    required={'date','reporter_code','flow','tonnes'}
    if not required.issubset(d): raise ValueError(f'Missing columns: {required-set(d)}')
    d['date']=pd.to_datetime(d.date,errors='raise').dt.to_period('M').dt.to_timestamp()
    d=d.loc[(d.date<CUTOFF)&(d.date>=CAL[0])].copy()
    d['reporter_code']=pd.to_numeric(d.reporter_code,errors='raise')
    d=d.loc[d.flow.astype(str).str.upper().eq('X') & d.reporter_code.isin(GCC)].copy()
    if d.duplicated(['date','reporter_code']).any():
        raise ValueError('Duplicate country-month export rows. Filter to world, HS310210, all modes/customs before using.')
    d['tonnes']=pd.to_numeric(d.tonnes,errors='raise')
    if (d.tonnes<0).any(): raise ValueError('Negative export mass')
    d['tonnes']=d.tonnes.where(np.isfinite(d.tonnes))
    wide=d.pivot(index='date',columns='reporter_code',values='tonnes').reindex(index=CAL,columns=list(GCC))
    coverage=pd.DataFrame({'country':list(GCC.values()),'reporter_code':list(GCC), 'months_reported':wide.notna().sum().values, 'months_with_portwatch':wide.loc['2019':].notna().sum().values})
    coverage['months_missing']=len(CAL)-coverage.months_reported
    chosen=wide[list(countries)]
    target=chosen.sum(axis=1,min_count=len(countries)).rename('target')
    return target,coverage,wide

def make_features(target,transport,trade_lag=2,traffic_lag=1):
    # Index = forecast origin month t, prediction for t+1. All shifts on regular calendar.
    if trade_lag<0 or traffic_lag<0: raise ValueError('Lags cannot be negative')
    y=target.reindex(CAL); p=transport.reindex(CAL)
    known=y.shift(trade_lag)
    d=pd.DataFrame(index=CAL)
    d['last_known']=known
    d['mean3_known']=known.rolling(3,min_periods=3).mean()
    for r,col in zip(['hormuz','bab'],ROUTES):
        d[r+'_change']=p[col].pct_change(fill_method=None).shift(traffic_lag)
    d['target']=y.shift(-1)
    d['target_date']=d.index+pd.offsets.MonthBegin(1)
    d['label_available']=d.target_date+pd.offsets.MonthBegin(trade_lag) if trade_lag else d.target_date
    # MonthBegin(0) is exact for month starts; explicit handling above.
    d=d.replace([np.inf,-np.inf],np.nan)
    return d.loc[d.target_date<CUTOFF]

def rolling_predict(d, min_train=18, ks=(3,5,7)):
    """Same origins and training rows for all models; no test and no future labels."""
    rows=[]
    clean=d.dropna(subset=FULL+['target']).copy()
    for origin,row in clean.loc[clean.target_date.between('2021-01-01','2023-09-01')].iterrows():
        train=clean.loc[(clean.index<origin)&(clean.label_available<=origin)]
        if len(train)<max(min_train,max(ks)): continue
        result=dict(origin=origin,target_date=row.target_date,actual=row.target,baseline=row.last_known,n_train=len(train))
        for name,cols in [('history',BASE),('transport',FULL)]:
            x=train[cols]; y=train.target; q=clean.loc[[origin],cols]
            model=make_pipeline(StandardScaler(),LinearRegression()).fit(x,y)
            result['linear_'+name]=max(0.,float(model.predict(q)[0]))
            for k in ks:
                model=make_pipeline(StandardScaler(),KNeighborsRegressor(n_neighbors=k)).fit(x,y)
                result[f'knn_{name}_{k}']=max(0.,float(model.predict(q)[0]))
        rows.append(result)
    return pd.DataFrame(rows)

def score(pred,models):
    if pred.empty: return pd.DataFrame()
    err=pred.actual-pred.baseline; bm=float(np.mean(err**2)); ba=float(np.mean(abs(err)))
    return pd.DataFrame([{'model':m,'n':len(pred),'MAE':float(np.mean(abs(pred.actual-pred[m]))),'RMSE':float(np.sqrt(np.mean((pred.actual-pred[m])**2))),'MSE_ratio':float(np.mean((pred.actual-pred[m])**2)/bm) if bm>0 else np.nan,'MAE_ratio':float(np.mean(abs(pred.actual-pred[m]))/ba) if ba>0 else np.nan} for m in models])

def validate(d):
    pred=rolling_predict(d)
    if pred.empty: return pred,pd.DataFrame(),{},pd.DataFrame()
    tune=pred.loc[pred.target_date<'2023-01-01']; check=pred.loc[pred.target_date>='2023-01-01']
    if len(tune)<6 or len(check)<3: return pred,pd.DataFrame(),{},pd.DataFrame()
    candidates=[c for c in pred if c.startswith('knn_')]
    tuning=score(tune,candidates)
    chosen={}
    for group in ['history','transport']:
        sub=tuning.loc[tuning.model.str.startswith('knn_'+group+'_')]
        chosen[group]=sub.sort_values(['MSE_ratio','model']).iloc[0].model
    models=['baseline','linear_history','linear_transport',chosen['history'],chosen['transport']]
    metrics=pd.concat([score(tune,models).assign(period='2021–2022 selection'),score(check,models).assign(period='2023 Jan–Sep validation')],ignore_index=True)
    return pred,metrics,chosen,tuning
