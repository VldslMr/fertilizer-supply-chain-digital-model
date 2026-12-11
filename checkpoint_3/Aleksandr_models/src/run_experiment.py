"""Reproduce the pre-test export experiment, quality checks and charts."""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from export_model import load_trade, load_transport, make_features, validate, CUTOFF, CAL, FULL, GCC

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT/'reports/export_initial'
REPORT.mkdir(exist_ok=True)
TRADE = ROOT/'data/raw/comtrade_urea_monthly.csv'
TRANSPORT = ROOT/'data/raw/transport_features_pretest.csv'

def quality():
    d=pd.read_csv(TRADE,parse_dates=['date'])
    d=d.loc[d.date<CUTOFF].copy()
    assert not d.duplicated(['date','reporter_code','flow']).any()
    assert not d.tonnes.lt(0).any()
    coverage=d.groupby('country').agg(rows=('date','size'),reported=('reported','sum'),numeric_months=('tonnes','count'))
    coverage['missing_mass']=coverage.rows-coverage.numeric_months
    coverage['coverage_pct']=100*coverage.numeric_months/coverage.rows
    coverage['months_with_portwatch']=d.loc[d.date>='2019-01-01'].groupby('country').tonnes.count()
    coverage.to_csv(REPORT/'coverage.csv')
    # Fit descriptive statistics and IQR on the initial training history only.
    train=d.loc[d.date<'2021-01-01'].copy()
    stats=train.groupby('country').tonnes.describe()
    stats.to_csv(REPORT/'train_statistics.csv')
    q=train.groupby('country').tonnes.quantile([.25,.75]).unstack()
    q.columns=['q1','q3']; q['lo']=q.q1-1.5*(q.q3-q.q1);q['hi']=q.q3+1.5*(q.q3-q.q1)
    z=train.join(q,on='country')
    z=z.loc[(z.tonnes<z.lo)|(z.tonnes>z.hi)]
    z.to_csv(REPORT/'train_outlier_candidates.csv',index=False)
    grid=d.pivot(index='country',columns='date',values='tonnes').notna()
    fig,ax=plt.subplots(figsize=(12,3.8))
    ax.imshow(grid.values,aspect='auto',interpolation='nearest',cmap='Greys')
    ax.set_yticks(range(len(grid)),grid.index)
    ticks=list(range(0,len(grid.columns),12))
    ax.set_xticks(ticks,[str(grid.columns[i].year) for i in ticks],rotation=45)
    ax.set_title('Trade mass availability (black = observed; white = missing)')
    fig.tight_layout();fig.savefig(REPORT/'coverage.png',dpi=150);plt.close(fig)
    # Trade proxy data for price model: lagged observations, not actual tender awards.
    proxies=pd.DataFrame(index=CAL)
    for code,name in [(156,'china_urea_export_tonnes'),(699,'india_urea_import_tonnes')]:
        s=d.loc[d.reporter_code.eq(code)].set_index('date').tonnes.reindex(CAL)
        proxies[name+'_lag2']=s.shift(2)
        proxies[name+'_lag2_available']=s.shift(2).notna().astype(int)
    proxies.index.name='date'
    proxies.to_csv(ROOT/'data/processed/trade_features_lag2_pretest.csv')
    return d,coverage,stats,z

def experiment(lag=2):
    target,cov,wide=load_trade(TRADE,[682])
    transport=load_transport(TRANSPORT)
    features=make_features(target,transport,trade_lag=lag)
    pred,metrics,chosen,tune=validate(features)
    return target,wide,features,pred,metrics,chosen,tune

def main():
    d,cov,stats,z=quality()
    target,wide,features,pred,metrics,chosen,tune=experiment()
    features.to_csv(ROOT/'data/processed/saudi_export_model_features.csv',index_label='origin')
    pred.to_csv(REPORT/'rolling_predictions.csv',index=False)
    metrics.to_csv(REPORT/'model_metrics.csv',index=False)
    tune.to_csv(REPORT/'knn_selection.csv',index=False)
    sensitivity=[]
    for lag in (1,2,3,4):
        _,_,_,_,met,_,_=experiment(lag)
        sensitivity.append(met.assign(trade_lag=lag))
    pd.concat(sensitivity,ignore_index=True).to_csv(REPORT/'lag_sensitivity.csv',index=False)
    check=pred.loc[pred.target_date>='2023-01-01']
    fig,ax=plt.subplots(figsize=(10,4))
    for col,name in [('actual','Actual'),('baseline','Naive'),('linear_transport','Linear + PortWatch'),(chosen['transport'],'KNN + PortWatch')]:
        ax.plot(check.target_date,check[col]/1000,marker='o',label=name)
    ax.set(ylabel='Thousand tonnes',title='Saudi Arabia urea exports: rolling validation Jan–Sep 2023')
    ax.legend();fig.autofmt_xdate();fig.tight_layout();fig.savefig(REPORT/'validation_predictions.png',dpi=150);plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,4))
    target.loc['2015':'2020'].div(1000).plot(ax=ax,marker='.',title='Saudi Arabia exports: initial training history')
    ax.set_ylabel('Thousand tonnes');fig.tight_layout();fig.savefig(REPORT/'training_export.png',dpi=150);plt.close(fig)
    print(metrics.to_string(index=False))
    return metrics

if __name__=='__main__':
    main()
