"""Reproduce EDA, baseline ratios, coverage and figures from uploaded data/results."""
from pathlib import Path
import numpy as np,pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent
def run():
    out=ROOT/'reports';out.mkdir(exist_ok=True)
    d=pd.read_csv(ROOT/'data/cif_download/route_cif_pretest.csv',parse_dates=['date'])
    if (d.date>=pd.Timestamp('2023-10-01')).any(): raise ValueError('Holdout found')
    d['eligible_target']=d.tonnes.ge(100)&d.cif_usd_t.gt(0)&np.isfinite(d.cif_usd_t)
    summary=d.groupby(['origin','dest']).agg(months=('date','size'),reported=('reported','sum'),valid_cif=('cif_usd_t','count'),usable=('eligible_target','sum')).reset_index()
    summary['missing_cif']=summary.months-summary.valid_cif
    summary.to_csv(out/'cif_data_audit.csv',index=False)
    s=summary.sort_values('usable')
    labels=s.origin.str.extract(r'\(([A-Z]+)\)$')[0]+' в '+s.dest.str.extract(r'\(([A-Z]+)\)$')[0]
    fig,ax=plt.subplots(figsize=(8,9))
    ax.barh(labels,s.months,color='#e1e6eb',label='Calendar months')
    ax.barh(labels,s.usable,color='#386e9d',label='CIF + shipment ≥100 t')
    ax.set_xlabel('Months (April 2015:September 2023)');ax.set_title('CIF data coverage by country pair');ax.legend(loc='lower right');fig.tight_layout()
    fig.savefig(out/'cif_coverage.png',dpi=150);plt.close(fig)
    pred=pd.read_csv(out/'rolling_predictions.csv')
    sel=pd.read_csv(out/'selected_predictions.csv').query("split=='validation'")
    data=[]
    for h,g in sel.groupby('horizon'):
        naive=pred.query("split=='validation' and model=='naive' and horizon==@h")
        spread=pred.query("split=='validation' and model=='spread' and horizon==@h")
        mse=np.mean((naive.actual-naive.prediction)**2)
        data.append(dict(horizon=h,model=g.model.iloc[0],n=len(g),routes=g.route.nunique(),
                    point_mse_ratio=np.mean((g.actual-g.prediction)**2)/mse,
                    p50_mse_ratio=np.mean((g.actual-g.p50)**2)/mse,
                    p50_mae=np.mean(abs(g.actual-g.p50)),
                    spread_mse_ratio=np.mean((spread.actual-spread.prediction)**2)/mse,
                    interval_coverage=g.actual.between(g.p10,g.p90).mean(),
                    below_p10=(g.actual<g.p10).mean(),above_p90=(g.actual>g.p90).mean()))
    metrics=pd.DataFrame(data);metrics.to_csv(out/'selected_validation_summary.csv',index=False)
    x=np.arange(len(metrics))
    fig,axs=plt.subplots(1,2,figsize=(10,4))
    axs[0].bar(x-.18,metrics.point_mse_ratio,.36,label='Point model',color='#386e9d')
    axs[0].bar(x+.18,metrics.p50_mse_ratio,.36,label='Calibrated P50',color='#85a9c8')
    axs[0].axhline(1,color='#555555',ls='--',label='Last known CIF baseline')
    axs[0].set_xticks(x,metrics.horizon);axs[0].set_xlabel('Horizon, months');axs[0].set_ylabel('MSE ratio');axs[0].legend(fontsize=8);axs[0].set_title('Validation error')
    axs[1].bar(x,metrics.interval_coverage,color='#386e9d')
    axs[1].axhline(.8,color='#555555',ls='--',label='Nominal coverage 80%')
    axs[1].set_xticks(x,metrics.horizon);axs[1].set_ylim(0,1);axs[1].set_xlabel('Horizon, months');axs[1].set_ylabel('Fraction within P10:P90');axs[1].legend(fontsize=8);axs[1].set_title('Interval undercoverage')
    fig.tight_layout();fig.savefig(out/'cif_validation.png',dpi=150);plt.close(fig)
    print(summary.usable.sum(), d.cif_usd_t.notna().sum(),len(d));print(metrics.to_string(index=False))
if __name__=='__main__':run()
