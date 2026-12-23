"""Generate scenario examples, interval diagnostics and plots (no holdout facts)."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from netback_service import forecast_netback, supported_routes

ROOT=Path(__file__).resolve().parent
R=ROOT/'reports'
EX=ROOT/'examples'

def run():
    demo=pd.read_csv(R/'adaptive_demo_forecast.csv')
    details=[]
    # Assumptions only, not retrospective observed war-risk rates.
    scenarios={
      'base':dict(war_gulf_pct=.1,war_red_sea_pct=.1,extra_wait_days=0,hormuz_closed=False,scenario='normal'),
      'red_sea_bypass':dict(war_gulf_pct=.1,war_red_sea_pct=.1,extra_wait_days=0,hormuz_closed=False,scenario='no_red_sea'),
      'higher_risk_wait':dict(war_gulf_pct=1.,war_red_sea_pct=1.,extra_wait_days=5,hormuz_closed=False,scenario='normal'),
      'hormuz_closed':dict(war_gulf_pct=.1,war_red_sea_pct=.1,extra_wait_days=0,hormuz_closed=True,scenario='normal')
    }
    for route in supported_routes():
        if not ((demo.origin==route['origin'])&(demo.dest==route['dest'])).any():continue
        for label,params in scenarios.items():
            output=forecast_netback(route['origin'],route['dest'],'2023-09',cargo_insurance_usd_t=1,**params)
            q=output['quote']
            for row in output['forecasts']:
                rec=dict(origin_country=route['origin_country'],dest_country=route['dest_country'],
                         origin=route['origin'],dest=route['dest'],logistics_scenario=label,
                         as_of=row['as_of'],target_month=row['target_month'],horizon=row['horizon'],
                         status=row['status'],delivery_usd_t=q['delivery_usd_t'],sea_days_one_way=q['sea_days_one_way'],
                         round_trip_days=q['round_trip_days'],point_cif=row['point_cif'],
                         point_marine_netback=row['point_marine_netback'])
                for k in ('p10','p50','p90'):
                    rec['cif_'+k]=row[k]
                    rec['netback_'+k]=None if row['marine_netback'] is None else row['marine_netback'][k]
                details.append(rec)
    df=pd.DataFrame(details)
    df.to_csv(R/'netback_scenarios_asof_2023_09.csv',index=False)
    for label,origin,dest,params in [
        ('netback_demo','Saudi Arabia','India',scenarios['base']),
        ('netback_closed','Saudi Arabia','India',scenarios['hormuz_closed'])]:
        example=forecast_netback(origin,dest,'2023-09',cargo_insurance_usd_t=1,**params)
        (EX/(label+'.json')).write_text(json.dumps(example,ensure_ascii=False,allow_nan=False,indent=2))
    # Purely illustrative external forecast for service contract, not Lisa's actual price.
    fake=[dict(as_of='2026-09-01',target_month=pd.Period('2026-09','M').__add__(h).start_time.date().isoformat(),
               horizon=h,p10=340,p50=400,p90=460) for h in (1,2,3)]
    result=forecast_netback('Saudi Arabia','India','2026-09',external_prices=fake,price_basis='FOB',
                           price_source='Synthetic interface example (not a market forecast)',war_gulf_pct=.1)
    (EX/'external_fob_demo.json').write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2))
    metric=pd.read_csv(R/'adaptive_interval_metrics.csv').drop(columns=['baseline_mse','central_mse_ratio'],errors='ignore')
    base=pd.read_csv(R/'model_metrics.csv').query("split=='validation' and model=='naive'")[['horizon','mse']].rename(columns={'mse':'baseline_mse'})
    metric=metric.merge(base,on='horizon')
    metric['central_mse_ratio']=metric.central_mse/metric.baseline_mse
    metric.to_csv(R/'adaptive_interval_metrics.csv',index=False)
    fig,ax=plt.subplots(figsize=(8,4.6))
    for i,(name,col) in enumerate([('fixed','#9CA3AF'),('adaptive','#147D8E')]):
        m=metric[metric.method==name]
        bars=ax.bar(m.horizon+(i-.5)*.32,m.coverage*100,width=.3,label=name.capitalize(),color=col)
        ax.bar_label(bars,fmt='%.1f%%',padding=3,fontsize=9)
    ax.axhline(80,ls='--',c='#D97706',label='Nominal 80%')
    ax.set(xticks=[1,2,3],xlabel='Forecast horizon, months',ylabel='Empirical coverage, %',ylim=(0,100),title='CIF price scenarios: historical validation coverage')
    ax.legend(loc='lower left',frameon=False);fig.tight_layout();fig.savefig(R/'adaptive_interval_coverage.png',dpi=160);plt.close(fig)

    sub=df[(df.origin_country=='Saudi Arabia')&(df.dest_country=='USA')&(df.horizon==1)]
    if not sub.empty:
        visible=sub[sub.status!='blocked']
        fig,ax=plt.subplots(figsize=(8,4.6))
        x=np.arange(len(visible))
        ax.bar(x,visible.netback_p50,width=.55,color='#147D8E',label='Marine netback P50')
        ax.bar(x,visible.delivery_usd_t,bottom=visible.netback_p50,width=.55,color='#E0AE58',label='Estimated delivery')
        ax.set_xticks(x,visible.logistics_scenario.str.replace('_',' '));ax.set_ylabel('USD/t')
        ax.set_title('Saudi Arabia to USA: fixed CIF, changing logistics assumptions')
        ax.legend(frameon=False);fig.tight_layout();fig.savefig(R/'netback_sensitivity.png',dpi=160);plt.close(fig)
    print(metric.to_string(index=False))
    print(df.groupby(['logistics_scenario','status']).size().to_string())

if __name__=='__main__':run()
