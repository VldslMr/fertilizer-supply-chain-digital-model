"""Pre-test rolling-origin validation, Saudi urea exports."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.neighbors import KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
CUT=pd.Timestamp('2023-10-01')
CAL=pd.date_range('2010-01-01','2023-09-01',freq='MS')
BASE=['last_known','mean3_known']; TRAFFIC=['hormuz_change','bab_change']
SETS={'history':BASE,'traffic':BASE+TRAFFIC,'lags':BASE+['mean6_known','previous_year'],'season':BASE+['sin_month','cos_month'],'traffic_lags':BASE+TRAFFIC+['mean6_known','previous_year'],'traffic_season':BASE+TRAFFIC+['sin_month','cos_month'],'capacity':BASE+['hormuz_capacity_change','bab_capacity_change']}
ALL=list(dict.fromkeys(sum(SETS.values(),[])))

def load():
    a=pd.read_csv(ROOT/'data/raw/comtrade_urea_monthly.csv',parse_dates=['date']);a=a.loc[(a.date<CUT)&(a.reporter_code==682)&(a.flow=='X')];assert not a.date.duplicated().any()
    y=a.set_index('date').tonnes.reindex(CAL).astype(float);assert (y.dropna()>=0).all()
    p=pd.read_csv(ROOT/'data/raw/transport_features_pretest.csv',parse_dates=['date']);p=p.loc[p.date<CUT].set_index('date').reindex(CAL);assert p.index.is_unique
    for r in ['hormuz','bab_el_mandeb']:
        p.loc[p[r+'_coverage_share']<1-1e-8,[r+'_n_dry_bulk_mean',r+'_capacity_dry_bulk_mean']]=np.nan
    return y,p

def features(y,p,h=1,lag=2):
    d=pd.DataFrame(index=CAL);known=y.shift(lag)
    d['last_known']=known;d['mean3_known']=known.rolling(3,min_periods=3).mean();d['mean6_known']=known.rolling(6,min_periods=6).mean()
    assert 12-h>=lag
    d['previous_year']=y.shift(12-h);d['target_date']=d.index+pd.DateOffset(months=h)
    angle=2*np.pi*(d.target_date.dt.month-1)/12;d['sin_month']=np.sin(angle);d['cos_month']=np.cos(angle)
    for r,s in [('hormuz','hormuz'),('bab_el_mandeb','bab')]:
        d[s+'_change']=p[r+'_n_dry_bulk_mean'].pct_change(fill_method=None).shift(1)
        d[s+'_capacity_change']=p[r+'_capacity_dry_bulk_mean'].pct_change(fill_method=None).shift(1)
    d['actual']=y.shift(-h);d['label_available']=d.target_date+pd.DateOffset(months=lag)
    return d.loc[d.target_date<CUT].replace([np.inf,-np.inf],np.nan)

def candidates():
    return [(f'linear_{g}',g,'linear',None) for g in SETS]+[(f'ridge_{g}_a{a}',g,'ridge',a) for g in SETS for a in [1,10,100]]+[(f'knn_{g}_k{k}',g,'knn',k) for g in ['history','traffic'] for k in [3,5,7,9]]

def predict(d):
    clean=d.dropna(subset=ALL+['actual']); rows=[]
    for origin,row in clean.loc[clean.target_date.between('2021-01-01','2023-09-01')].iterrows():
        train=clean.loc[(clean.index<origin)&(clean.label_available<=origin)]
        if len(train)<18:continue
        assert train.label_available.max()<=origin and row.target_date<CUT
        out={'origin':origin,'target_date':row.target_date,'actual':row.actual,'n_train':len(train),'baseline':row.last_known,'mean3_baseline':row.mean3_known,'seasonal_baseline':row.previous_year}
        yy=train.actual.to_numpy(); tt=clean.loc[[origin],ALL].to_numpy()
        for g,cols in SETS.items():
            idx=[ALL.index(c) for c in cols]; X=train[cols].to_numpy(); Q=tt[:,idx]
            scaler=StandardScaler().fit(X); X=scaler.transform(X); Q=scaler.transform(Q)
            for name,gg,alg,param in candidates():
                if gg!=g:continue
                if alg=='knn':
                    # Uniform-weight Euclidean KNN on standardized predictors.
                    near=np.argsort(np.sum((X-Q)**2,axis=1),kind='stable')[:param]; value=yy[near].mean()
                else:
                    est=LinearRegression() if alg=='linear' else Ridge(alpha=param)
                    value=est.fit(X,yy).predict(Q)[0]
                out[name]=max(0.,float(value))
        rows.append(out)
    return pd.DataFrame(rows)

def metrics(p,names):
    mse0=np.mean((p.actual-p.baseline)**2);mae0=np.mean(abs(p.actual-p.baseline))
    return pd.DataFrame([{'model':n,'n':len(p),'MAE':np.mean(abs(p.actual-p[n])),'RMSE':np.sqrt(np.mean((p.actual-p[n])**2)),'MSE_ratio':np.mean((p.actual-p[n])**2)/mse0 if mse0 else np.nan,'MAE_ratio':np.mean(abs(p.actual-p[n]))/mae0 if mae0 else np.nan} for n in names])

def evaluate(y,p,h,lag):
    d=features(y,p,h,lag);pred=predict(d)
    # Model selection only uses target values published by first validation origin.
    end=pd.Timestamp('2023-01-01')-pd.DateOffset(months=h+lag)
    tune=pred.loc[pred.target_date<=end];check=pred.loc[pred.target_date>='2023-01-01']
    names=[s[0] for s in candidates()];baselines=['baseline','mean3_baseline','seasonal_baseline']
    sel=metrics(tune,names+baselines);winner=sel.loc[sel.model.isin(names)].sort_values(['MSE_ratio','model']).iloc[0].model
    choices={'selected_ml':winner}
    for g in SETS:
        options=[s[0] for s in candidates() if s[1]==g]
        choices[g]=sel.loc[sel.model.isin(options)].sort_values(['MSE_ratio','model']).iloc[0].model
    wanted=list(dict.fromkeys(baselines+['linear_history','linear_traffic','knn_history_k7','knn_traffic_k7']+list(choices.values())))
    val=metrics(check,wanted);val['selected_ml']=val.model.eq(winner)
    return d,pred,sel,val,choices,end

def main():
    out=ROOT/'reports/export_final';out.mkdir(exist_ok=True);y,p=load();all_s=[];all_v=[];picks=[];sens=[];allpred=[];cache={}
    for h in [1,3]:
        for lag in [1,2,3,4]:
            d,pr,sel,val,choice,end=evaluate(y,p,h,lag);cache[h,lag]=pr
            all_s.append(sel.assign(horizon=h,trade_lag=lag,selection_end=end));all_v.append(val.assign(horizon=h,trade_lag=lag));picks.append({'horizon':h,'trade_lag':lag,'selection_end':end,**choice})
            if lag==2:
                pr.to_csv(out/f'rolling_predictions_h{h}.csv',index=False);d.to_csv(out/f'features_h{h}.csv',index_label='origin')
                c=pr[pr.target_date>='2023-01-01'].copy();c['selected_ml']=c[choice['selected_ml']];c['horizon']=h;allpred.append(c[['origin','target_date','actual','baseline','mean3_baseline','seasonal_baseline','linear_traffic','selected_ml','horizon']])
                fig,ax=plt.subplots(figsize=(10,4))
                for col,label in [('actual','Actual'),('baseline','Last known'),('linear_traffic','Previous linear + PortWatch'),('selected_ml',choice['selected_ml'])]:ax.plot(c.target_date,c[col],marker='o',label=label)
                ax.set(title=f'Saudi urea export: {h}-month horizon, 2023 validation',ylabel='Tonnes');ax.legend(fontsize=8);fig.autofmt_xdate();fig.tight_layout();fig.savefig(out/f'predictions_h{h}.png',dpi=150);plt.close(fig)
    S=pd.concat(all_s,ignore_index=True);V=pd.concat(all_v,ignore_index=True);P=pd.DataFrame(picks);S.to_csv(out/'selection_metrics.csv',index=False);V.to_csv(out/'validation_metrics.csv',index=False);P.to_csv(out/'selected_models.csv',index=False);pd.concat(allpred).to_csv(out/'validation_predictions.csv',index=False)
    for h in [1,3]:
        winner=P.loc[(P.horizon==h)&(P.trade_lag==2),'selected_ml'].iloc[0]
        for lag in [1,2,3,4]:
            pr=cache[h,lag];check=pr[pr.target_date>='2023-01-01'];sens.append(metrics(check,['baseline','linear_traffic',winner]).assign(horizon=h,trade_lag=lag))
    pd.concat(sens).to_csv(out/'fixed_model_lag_sensitivity.csv',index=False)
    stability=[]
    for h,c in pd.concat(allpred).groupby('horizon'):
        e=(c.actual-c.selected_ml)**2; b=(c.actual-c.baseline)**2
        for i in c.index:
            # Index labels may repeat between horizons, but not within each horizon.
            stability.append({'horizon':h,'omitted_month':c.loc[i,'target_date'],'remaining_n':len(c)-1,'MSE_ratio':(e.sum()-e.loc[i])/(b.sum()-b.loc[i])})
    pd.DataFrame(stability).to_csv(out/'leave_one_month_out.csv',index=False)

    print(P.to_string(index=False));print(V[V.trade_lag.eq(2)].to_string(index=False));print(pd.concat(sens).to_string(index=False))
if __name__=='__main__':main()
