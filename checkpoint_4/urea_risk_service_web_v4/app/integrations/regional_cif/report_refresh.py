"""Rebuild visual evidence and a client API example from updated results."""
from pathlib import Path
import json
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
try:
    from .current_service import forecast_current_netback
    from .netback_service import supported_routes
except ImportError:
    from current_service import forecast_current_netback
    from netback_service import supported_routes
ROOT=Path(__file__).resolve().parent
R=ROOT/'reports/refresh'
def build():
    plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False})
    p=pd.read_csv(R/'final_test_metrics.csv')
    fig,ax=plt.subplots(figsize=(8,4.2))
    b=ax.bar(p.horizon,p.mse_ratio,color='#04776b',width=.6)
    ax.axhline(1,color='#666666',ls='--',label='Naive benchmark = 1')
    ax.set(xticks=p.horizon,ylim=(0,1.15),xlabel='Months from last observed market month',ylabel='MSE / naive MSE',title='Final holdout: regional CIF forecast vs naive')
    ax.bar_label(b,labels=[f'{v:.3f}' for v in p.mse_ratio],padding=4)
    ax.legend(frameon=False,loc='upper right');fig.tight_layout();fig.savefig(R/'final_test_mse.png',dpi=180);plt.close(fig)

    d=pd.read_csv(ROOT/'data/cif_refresh/route_cif_posttest.csv')
    d['valid']=d.cif_usd_t.gt(0)&d.tonnes.ge(100)
    g=d.groupby('date').valid.sum()
    fig,ax=plt.subplots(figsize=(9,4.2))
    ax.plot(pd.to_datetime(g.index),g,color='#04776b',marker='o',ms=3)
    ax.set(ylim=(0,26),ylabel='Usable bilateral observations (out of 26)',title='UN Comtrade: monthly availability after September 2023')
    ax.grid(axis='y',alpha=.2);fig.autofmt_xdate();fig.tight_layout();fig.savefig(R/'cif_refresh_coverage.png',dpi=180);plt.close(fig)
    r=forecast_current_netback('Saudi Arabia','Brazil',request_month='2026-12',inland_cost_usd_t=10,production_variable_cost_usd_t=100)
    (R/'current_netback_example.json').write_text(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
    result=pd.DataFrame(r['forecasts'])
    result[['target_month','observation_horizon','lisa_fob_p50','point_cif','p10','p50','p90','applied_delivery_usd_t','point_marine_netback','point_plant_margin','fob_model']].to_csv(R/'example_saudi_brazil.csv',index=False)
    fig,ax=plt.subplots(figsize=(8,4.2))
    labels=pd.to_datetime(result.target_month).dt.strftime('%b %Y')
    x=np.arange(len(result))
    ax.fill_between(x,result.p10,result.p90,color='#7fc8bd',alpha=.36,label='CIF empirical P10–P90')
    ax.plot(x,result.point_cif,'o-',color='#04776b',lw=2,label='Regional CIF, point')
    ax.plot(x,result.lisa_fob_p50,'s--',color='#345d95',label='FOB P50 (March: H4 extension)')
    ax.plot(x,result.point_marine_netback,'d-',color='#b76a22',label='Export-port netback, point')
    ax.set_xticks(x,labels);ax.set(ylabel='USD / metric tonne',title='Example: Saudi Arabia → Brazil, December 2026 issue')
    ax.legend(frameon=False,fontsize=9);ax.grid(axis='y',alpha=.2);fig.tight_layout();fig.savefig(R/'current_saudi_brazil.png',dpi=180);plt.close(fig)

    live=pd.read_csv(R/'live_cif_forecast.csv')
    active=set(zip(live.origin,live.dest))
    routes=pd.DataFrame(supported_routes())
    routes['forecast_mode']=['regional_cif_from_lisa' if (o,d) in active else 'global_fob_proxy' for o,d in zip(routes.origin,routes.dest)]
    routes.to_csv(R/'current_route_coverage.csv',index=False)
    print(f"Regional routes {len(active)}/{len(routes)}; current examples and figures generated.")
if __name__=='__main__':build()
