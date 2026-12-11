from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
CUTOFF=pd.Timestamp('2023-10-01')

def run(root=ROOT):
    root=Path(root); out=root/'data/processed'; out.mkdir(parents=True,exist_ok=True); reports=root/'reports/events'; reports.mkdir(exist_ok=True)
    e=pd.read_csv(root/'data/raw/events_registry_expanded_pretest.csv',parse_dates=['date']); p=pd.read_csv(root/'data/raw/urea_prices_pretest.csv',parse_dates=['date'])
    assert e.event_id.is_unique and e.story_key.is_unique and e.date.lt(CUTOFF).all()
    p=p.loc[(p.date<CUTOFF)&(p.date>='2010-01-01')].set_index('date').sort_index().urea.reindex(pd.date_range('2010-01-01','2023-09-01',freq='MS'))
    assert p.notna().all() and p.gt(0).all()
    e['month']=e.date.dt.to_period('M').dt.to_timestamp(); e['price_t']=e.month.map(p)
    e['family']=np.select([e.event_type.eq('import_tender'),e.event_type.eq('military_shipping_risk'),e.event_type.isin(['shipping_disruption','shipping_resumption']),e.event_type.eq('plant_outage'),e.country.eq('China'),e.country.eq('Russia')],['India tenders','Military / insurance risk','Shipping interruption / resumption','Plant curtailment','China export policy','Russia export policy'],default='Other export policy')
    for h in (1,3):
        target=e.month+pd.offsets.MonthBegin(h); e[f'target_month_{h}m']=target; e[f'price_{h}m']=target.map(p).where(target<CUTOFF); e[f'return_{h}m_pct']=(e[f'price_{h}m']/e.price_t-1)*100
    e.to_csv(out/'event_price_reactions.csv',index=False,encoding='utf-8-sig')
    def summarize(data,col):
        rows=[]
        for key,g in data.groupby(col,sort=True):
            g2=g.drop_duplicates('month'); r={'group':key,'stories':len(g),'unique_months':len(g2)}
            for h in (1,3):
                x=g2[f'return_{h}m_pct'].dropna(); r.update({f'n_{h}m':len(x),f'mean_{h}m_pct':x.mean(),f'median_{h}m_pct':x.median(),f'positive_share_{h}m':(x>0).mean() if len(x) else np.nan})
            rows.append(r)
        return pd.DataFrame(rows)
    s=summarize(e,'family'); s.to_csv(out/'summary_by_family.csv',index=False,encoding='utf-8-sig')
    summarize(e,'event_type').to_csv(out/'summary_by_type.csv',index=False,encoding='utf-8-sig')
    ep=e.copy(); ep['family_direction']=ep.family+' / '+ep.direction; summarize(ep,'family_direction').to_csv(out/'summary_by_direction.csv',index=False,encoding='utf-8-sig')
    strict=e[e.product_scope.isin(['urea','urea_included'])]; summarize(strict,'family').to_csv(out/'summary_urea_scope.csv',index=False,encoding='utf-8-sig')
    ref=pd.DataFrame([{'horizon_months':h,'n_months':int((p.shift(-h)/p-1).notna().sum()),'mean_pct':(p.shift(-h)/p-1).mean()*100,'median_pct':(p.shift(-h)/p-1).median()*100} for h in (1,3)])
    ref.to_csv(out/'unconditional_price_reaction.csv',index=False)
    m=pd.DataFrame(index=p.index); m.index.name='date'; m['coverage_verified']=0
    specs={'observed_india_tender_stories':e.family.eq('India tenders'),'observed_china_export_policy_stories':e.family.eq('China export policy'),'observed_russia_export_policy_stories':e.family.eq('Russia export policy'),'observed_military_shipping_risk_stories':e.event_type.eq('military_shipping_risk'),'observed_shipping_disruption_stories':e.event_type.eq('shipping_disruption'),'observed_plant_outage_stories':e.event_type.eq('plant_outage')}
    for name,mask in specs.items(): m[name]=e.loc[mask].groupby('month').story_key.nunique().reindex(m.index)
    for kind in ('reported_purchase','announced_tender'):
        f=e[e.family.eq('India tenders')&e.volume_kind.eq(kind)]; m['observed_india_'+kind+'_tonnes']=f.groupby('month').volume_tonnes.sum(min_count=1).reindex(m.index)
    m.to_csv(out/'event_features_partial_pretest.csv',encoding='utf-8-sig')
    plt.rcParams.update({'font.size':10}); fig,ax=plt.subplots(figsize=(11,6)); x=np.arange(len(s)); ax.barh(x-.18,s.mean_1m_pct,.33,label='1 month'); ax.barh(x+.18,s.mean_3m_pct,.33,label='3 months'); ax.set_yticks(x,s.group);ax.axvline(0,color='black',lw=.8); ax.set_xlabel('Mean urea price change, %'); ax.set_title('Selected event months: price reaction (pre-test only)'); ax.legend(); fig.tight_layout();fig.savefig(reports/'event_reactions.png',dpi=150);plt.close(fig)
    return e,s,ref,m

if __name__=='__main__':
    e,s,ref,m=run();print(s.round(2).to_string(index=False));print(ref.round(2).to_string(index=False))
