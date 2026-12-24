"""Pooled monthly customs CIF unit-value forecasting, CP4.
All backtest targets <= September 2023; trade availability assumed lag 2 months.
"""
from pathlib import Path
import math
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_squared_error, mean_absolute_error
try:
    from . import freight
except ImportError:
    import freight

ROOT=Path(__file__).resolve().parent
LIMIT=pd.Period('2023-09','M')
BASE=['last_relative','log_global','global_1m','global_3m','gas_1m','brent_1m','last_age','log_last_volume','season_sin','season_cos']
LOGISTICS=['log_freight','freight_1m','hormuz_change','bab_change','hormuz_missing','bab_missing']
MODELS=['naive','spread','ridge','ridge_logistics','rf','rf_logistics']
SPLITS={'selection':('2019-01','2020-06'),'calibration':('2021-01','2021-07'),'validation':('2022-01','2023-06')}

def month_index(df):
    return df.assign(date=pd.to_datetime(df.date).dt.to_period('M')).set_index('date').sort_index()

def inputs():
    d=pd.read_csv(ROOT/'data/cif_download/route_cif_pretest.csv')
    d['date']=pd.to_datetime(d.date).dt.to_period('M')
    d=d[d.date<=LIMIT].copy()
    # Predeclared small shipment flag; no upper price cutoff or winsorization of target.
    d['valid']=d.cif_usd_t.gt(0)&np.isfinite(d.cif_usd_t)&d.tonnes.ge(100)
    p=month_index(pd.read_csv(ROOT/'data/market/prices_2009_monthly.csv'))
    p=p[p.index<=LIMIT]
    b=month_index(pd.read_csv(ROOT/'data/market/transport_cost_monthly.csv'))[['bdi_avg']]
    p=p.join(b).dropna(subset=['bdi_avg'])
    w=month_index(pd.read_csv(ROOT/'data/market/transport_features_pretest.csv'))
    w=w[w.index<=LIMIT]
    return d,p,w

def features(data=None, limit=LIMIT, horizons=(1,2,3)):
    """Legacy features; explicit data/limit allow an isolated later evaluation."""
    d,p,w=inputs() if data is None else data
    limit=pd.Period(limit,"M")
    routes=freight.load_routes().query("scenario=='normal'")
    vessel=freight.load_vessel('Supramax')
    rows=[]
    for r in routes.itertuples(index=False):
        a=d[(d.origin==r.origin)&(d.dest==r.dest)].set_index('date').sort_index()
        price=a.cif_usd_t.where(a.valid)
        valid=price.dropna()
        # Price from latest reported trade month no later than origin-2.
        for t in pd.period_range('2015-07',limit,freq='M'):
            hist=valid.loc[:t-2]
            if len(hist)<12 or (t.ordinal-hist.index[-1].ordinal)>6 or t not in p.index or t-3 not in p.index: continue
            last=hist.index[-1]
            if last not in p.index: continue
            m=p.loc[t]; prev=p.loc[t-1]; prev3=p.loc[t-3]
            if not all(np.isfinite([m.urea,m.gas_europe,m.brent,m.bdi_avg,prev.urea,prev.gas_europe,prev.brent,prev.bdi_avg,prev3.urea])):continue
            def est(m):
                return freight.voyage_cost(r.distance_nm,vessel,freight.tc_rate(m.bdi_avg),freight.bunker_price(m.brent),via_suez=bool(r.via_suez))['total']
            f=est(m); fp=est(prev)
            def traffic(col,uses):
                if not uses: return 0.,0
                x=w[col] if col in w else pd.Series(dtype=float)
                # only prior completed month; missing is explicit not zero traffic
                v=x.get(t-1,np.nan); v0=x.get(t-2,np.nan)
                if not np.isfinite(v) or not np.isfinite(v0) or v0<=0 or v<=0: return np.nan,1
                return float(np.log(v/v0)),0
            h,hm=traffic('hormuz_n_dry_bulk_mean',r.via_hormuz)
            b,bm=traffic('bab_el_mandeb_n_dry_bulk_mean',r.via_bab_el_mandeb)
            data=dict(origin=r.origin,dest=r.dest,route=r.origin+' → '+r.dest,as_of=t,last_month=last,
                      last_price=float(hist.iloc[-1]),global_price=float(m.urea),last_global=float(p.loc[last,'urea']),
                      last_relative=float(np.log(hist.iloc[-1]/p.loc[last,'urea'])),log_global=float(np.log(m.urea)),
                      global_1m=np.log(m.urea/prev.urea),global_3m=np.log(m.urea/prev3.urea),
                      gas_1m=np.log(m.gas_europe/prev.gas_europe),brent_1m=np.log(m.brent/prev.brent),
                      last_age=t.ordinal-last.ordinal,log_last_volume=np.log(a.loc[last,'tonnes']),
                      log_freight=np.log(f),freight_1m=np.log(f/fp),hormuz_change=h,bab_change=b,
                      hormuz_missing=hm,bab_missing=bm)
            for horizon in horizons:
                target=t+horizon
                v=price.get(target,np.nan)
                rows.append(dict(**data,horizon=horizon,target_month=target,actual=v,
                    season_sin=np.sin(2*np.pi*target.month/12),season_cos=np.cos(2*np.pi*target.month/12),
                    y=np.log(v/m.urea) if np.isfinite(v) else np.nan))
    return pd.DataFrame(rows)

def estimator(name):
    num=BASE+(LOGISTICS if name.endswith('_logistics') else [])
    preprocess=ColumnTransformer([('n',make_pipeline(SimpleImputer(strategy='constant',fill_value=0),StandardScaler()),num),
                                  ('r',OneHotEncoder(handle_unknown='ignore',sparse_output=False),['route'])])
    model=Ridge(alpha=15) if name.startswith('ridge') else RandomForestRegressor(n_estimators=60,max_depth=5,min_samples_leaf=12,random_state=42,n_jobs=2)
    return make_pipeline(preprocess,model)

def predict(name, train, frame):
    if name=='naive':return frame.last_price.to_numpy()
    if name=='spread':return (frame.global_price*frame.last_price/frame.last_global).to_numpy()
    model=estimator(name)
    model.fit(train,train.y)
    return frame.global_price.to_numpy()*np.exp(model.predict(frame))

def walk(panel):
    parts=[]
    for split,(start,end) in SPLITS.items():
        for t in pd.period_range(start,end,freq='M'):
            for h in (1,2,3):
                train=panel[(panel.horizon==h)&(panel.target_month<=t-2)&panel.actual.notna()]
                val=panel[(panel.horizon==h)&(panel.as_of==t)&(panel.target_month<=LIMIT)&panel.actual.notna()]
                if len(train)<100 or val.empty: continue
                q=val[['origin','dest','route','as_of','target_month','horizon','actual','last_month']].copy()
                for name in MODELS:
                    q2=q.copy();q2['model']=name;q2['prediction']=predict(name,train,val);q2['split']=split
                    parts.append(q2)
        print('finished',split,flush=True)
    return pd.concat(parts,ignore_index=True)

def metrics(pred):
    rows=[]
    for (s,h,m),g in pred.groupby(['split','horizon','model']):
        rows.append(dict(split=s,horizon=h,model=m,n=len(g),mse=mean_squared_error(g.actual,g.prediction),
                         mae=mean_absolute_error(g.actual,g.prediction)))
    out=pd.DataFrame(rows)
    naive=out[out.model=='naive'][['split','horizon','mse']].rename(columns={'mse':'baseline_mse'})
    out=out.merge(naive,on=['split','horizon']);out['mse_ratio']=out.mse/out.baseline_mse
    return out.sort_values(['split','horizon','mse'])

def run():
    panel=features()
    pred=walk(panel)
    met=metrics(pred)
    chosen=met[met.split=='selection'].sort_values('mse').groupby('horizon',as_index=False).first()[['horizon','model']]
    selected=pred.merge(chosen,on=['horizon','model'])
    cal=selected[selected.split=='calibration'].copy();cal['log_error']=np.log(cal.actual/cal.prediction)
    quant=cal.groupby('horizon').log_error.quantile([.1,.5,.9]).unstack()
    quant.columns=['q10','q50','q90'];quant=quant.reset_index()
    selected=selected.merge(quant,on='horizon')
    for k in ('10','50','90'):selected['p'+k]=selected.prediction*np.exp(selected['q'+k])
    val=selected[selected.split=='validation'].copy()
    val['covered']=val.actual.between(val.p10,val.p90)
    coverage=val.groupby('horizon').agg(n=('actual','size'),coverage=('covered','mean'),actual_mean=('actual','mean'))
    cov=coverage.reset_index().merge(chosen,on='horizon')
    out=ROOT/'reports';out.mkdir(exist_ok=True)
    for name,obj in [('model_metrics',met),('selected_models',chosen),('calibration_quantiles',quant),
                     ('validation_coverage',cov),('rolling_predictions',pred),('selected_predictions',selected)]:
        obj.to_csv(out/(name+'.csv'),index=False)
    # Forecast from last pretest observation only; never compare against holdout outcomes.
    demo=[]
    for h in (1,2,3):
        t=LIMIT
        train=panel[(panel.horizon==h)&(panel.target_month<=t-2)&panel.actual.notna()]
        future=panel[(panel.horizon==h)&(panel.as_of==t)]
        if future.empty:continue
        model=chosen.loc[chosen.horizon==h,'model'].iloc[0]
        q=quant.loc[quant.horizon==h].iloc[0]
        point=predict(model,train,future)
        result=future[['origin','dest','as_of','target_month','horizon','last_month']].copy()
        result['model']=model
        for k in ('10','50','90'):result['p'+k]=point*np.exp(q['q'+k])
        demo.append(result)
    pd.concat(demo).to_csv(out/'demo_forecast_asof_2023_09.csv',index=False)
    print(met[met.split=='validation'].to_string(index=False));print(chosen.to_string(index=False));print(cov.to_string(index=False))
if __name__=='__main__':run()
