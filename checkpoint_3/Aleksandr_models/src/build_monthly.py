"""Combine pre-test logistics, trade, registry and headline indicators. Run from any directory."""
from pathlib import Path
import re
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from train_news import make_model
ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'data/raw'; OUT=ROOT/'data/processed'; REPORT=ROOT/'reports/integration'
CUT=pd.Timestamp('2023-10-01'); CAL=pd.date_range('2010-01-01','2023-09-01',freq='MS',name='date')
COUNTRIES={'Bahrain':'bahrain','Kuwait':'kuwait','Oman':'oman','Qatar':'qatar','Saudi Arabia':'saudi_arabia','United Arab Emirates':'uae','China':'china','India':'india'}
PORTS=['hormuz','bab_el_mandeb']
# At month t, trade reference month t-2 is assumed available; maritime/news t-1.
TRADE_LAG=2

def load(name,date='date'):
    x=pd.read_csv(RAW/name,parse_dates=[date]); assert x[date].notna().all() and (x[date]<CUT).all(),name
    return x

def month(x):return x.dt.to_period('M').dt.to_timestamp()
def norm(s):return re.sub(r'[^a-z0-9]+',' ',str(s).lower()).strip()
def save(x,name,index=True):x.to_csv(OUT/name,index=index,encoding='utf-8-sig',float_format='%.10g')

def news_indicators():
    n=load('news_candidates_pretest.csv','published_date').sort_values(['published_date','article_id']).copy()
    assert n.article_id.is_unique
    n['month']=month(n.published_date);n['norm']=n.text.map(norm)
    # Conservative chronological deduplication: exact normalized headline, same source, within 7 days.
    # Prior fuzzy clusters sometimes merged different places or an announcement and a later decision.
    seen={};keep=[];ids=[]
    for r in n.itertuples():
        key=(r.source,r.norm); prev=seen.get(key)
        if prev is None or (r.published_date-prev[0]).days>7:
            seen[key]=(r.published_date,r.article_id);keep.append(True);ids.append(r.article_id)
        else:keep.append(False);ids.append(prev[1])
    n['story_id_conservative']=ids;n['first_story_publication']=keep
    s=n[n.first_story_publication].copy()
    a=load('news_headline_review_350.csv','published_date');a['norm']=a.text.map(norm)
    a['rel']=a.relevance_review.map({'relevant':1,'irrelevant':0})
    a['risk']=pd.to_numeric(a.risk_review,errors='coerce').where(a.rel.eq(1))
    a=a.merge(n[['article_id','story_id_conservative']],on='article_id',how='left',validate='one_to_one');assert a.story_id_conservative.notna().all()
    a=a.sort_values('published_date').drop_duplicates('story_id_conservative')
    cover=pd.read_csv(RAW/'archive_coverage.csv');cover['date']=pd.to_datetime(cover.month+'-01');assert cover.date.max()<CUT and cover.date.is_unique
    m=pd.DataFrame(index=CAL);m['fd_archive_status']=cover.set_index('date').status.reindex(CAL).fillna('not_requested')
    ok=m.fd_archive_status.eq('ok_parsed');m['fd_archive_parsed']=ok.astype(int)
    m['fd_headlines_observed']=n.groupby('month').size().reindex(CAL).where(ok)
    m['fd_candidate_stories']=s.groupby('month').size().reindex(CAL).where(ok)
    for c in ['fd_relevant_stories_est','fd_risk_stories_est','fd_risk_share_est','fd_relevance_train_n','fd_risk_train_n']:m[c]=np.nan
    s['relevance_pred']=np.nan;s['risk_pred']=np.nan;s['model_fit_before']=pd.NaT
    for t in CAL[ok]:
        q=s[s.month.eq(t)];hist=a[(a.published_date<t)&~a.story_id_conservative.isin(q.story_id_conservative)&~a.norm.isin(q.norm)]
        rel=hist.dropna(subset=['rel']); risk=hist.dropna(subset=['risk'])
        m.loc[t,['fd_relevance_train_n','fd_risk_train_n']]=[len(rel),len(risk)]
        # Do not publish estimates from models with fewer than five training examples in either class.
        if len(q)==0 or rel.rel.value_counts().reindex([0,1],fill_value=0).min()<5 or risk.risk.value_counts().reindex([0,1],fill_value=0).min()<5:continue
        assert rel.published_date.max()<t and risk.published_date.max()<t
        rmodel=make_model().fit(rel.text,rel.rel);kmodel=make_model().fit(risk.text,risk.risk)
        pred=rmodel.predict(q.text);relevant=q.index[pred==1];s.loc[q.index,'relevance_pred']=pred;s.loc[q.index,'model_fit_before']=t
        risk_n=0
        if len(relevant):
            rp=kmodel.predict(s.loc[relevant,'text']);s.loc[relevant,'risk_pred']=rp;risk_n=int(rp.sum())
        m.loc[t,['fd_relevant_stories_est','fd_risk_stories_est','fd_risk_share_est']]=[len(relevant),risk_n,risk_n/len(relevant) if len(relevant) else np.nan]
    assert (m.fd_risk_share_est.dropna().between(0,1)).all()
    save(s[['published_date','source','url','text','article_id','story_id_conservative','relevance_pred','risk_pred','model_fit_before']],'fd_story_predictions.csv',False)
    return m,n,s

def build():
    OUT.mkdir(parents=True,exist_ok=True);REPORT.mkdir(exist_ok=True)
    p=load('transport_features_pretest.csv').set_index('date').reindex(CAL);assert p.index.is_unique
    for r in PORTS:
        valid=p[r+'_coverage_share'].ge(1-1e-8)
        for k in ['n_dry_bulk','capacity_dry_bulk']:
            col=f'{r}_{k}_mean';p[col]=p[col].where(valid);p[col+'_mom']=p[col].pct_change(fill_method=None).replace([np.inf,-np.inf],np.nan)
    t=load('comtrade_urea_monthly.csv');assert not t.duplicated(['date','country','flow']).any();assert t.tonnes.dropna().ge(0).all()
    assert t.country.map(COUNTRIES).notna().all() and ((t.country.eq('India')&t.flow.eq('M'))|(~t.country.eq('India')&t.flow.eq('X'))).all()
    trade=pd.DataFrame(index=CAL)
    for country,slug in COUNTRIES.items():
        c=t[t.country.eq(country)].set_index('date').reindex(CAL);name=f'{slug}_urea_{"import" if country=="India" else "export"}_tonnes'
        trade[name]=c.tonnes
        trade[name+'_mom']=c.tonnes.pct_change(fill_method=None).replace([np.inf,-np.inf],np.nan)
    gcc=[f'{s}_urea_export_tonnes' for s in ['bahrain','kuwait','oman','qatar','saudi_arabia','uae']]
    trade['gcc_reporters_with_weight']=trade[gcc].notna().sum(axis=1)
    trade['gcc_export_tonnes_observed_sum']=trade[gcc].sum(axis=1,min_count=1)
    trade['gcc_export_tonnes_all6']=trade[gcc].sum(axis=1,min_count=6)
    e=load('events_registry_expanded_pretest.csv');assert e.story_key.is_unique;e['month']=month(e.date)
    event=pd.DataFrame(index=CAL);event['registry_coverage_verified']=0
    specs={'china_policy':e.country.eq('China'),'china_tightening':e.country.eq('China')&e.direction.eq('tightening'),'china_easing':e.country.eq('China')&e.direction.eq('easing'),'russia_policy':e.country.eq('Russia'),'india_tender':e.event_type.eq('import_tender'),'military_shipping_risk':e.event_type.eq('military_shipping_risk'),'shipping_disruption':e.event_type.eq('shipping_disruption'),'plant_outage':e.event_type.eq('plant_outage')}
    for k,mask in specs.items():event['registry_'+k+'_stories_observed']=e[mask].groupby('month').story_key.nunique().reindex(CAL)
    for kind in ['announced_tender','reported_purchase']:
        f=e[e.event_type.eq('import_tender')&e.volume_kind.eq(kind)];event['registry_india_'+kind+'_tonnes_observed']=f.groupby('month').volume_tonnes.sum(min_count=1).reindex(CAL)
    news,n,s=news_indicators()
    obs=pd.concat([p,trade,event,news],axis=1);assert obs.index.equals(CAL) and obs.columns.is_unique
    # Separate point-in-time table. Counts from incomplete registry remain diagnostic, not model-ready.
    ready=pd.concat([p.shift(1).add_suffix('_lag1'),trade.shift(TRADE_LAG).add_suffix('_lag2'),event.shift(1).add_suffix('_lag1'),news.shift(1).add_suffix('_lag1')],axis=1)
    for col in ['fd_archive_status_lag1']:ready[col]=ready[col].fillna('not_requested')
    # Core features only: exclude coverage/partial GCC sums, registry and other metadata. No target included.
    core=[f'{r}_{v}_mean{chg}_lag1' for r in PORTS for v in ['n_dry_bulk','capacity_dry_bulk'] for chg in ['', '_mom']]
    core+=['china_urea_export_tonnes_lag2','china_urea_export_tonnes_mom_lag2','india_urea_import_tonnes_lag2','india_urea_import_tonnes_mom_lag2','saudi_arabia_urea_export_tonnes_lag2','saudi_arabia_urea_export_tonnes_mom_lag2']
    core+=['fd_risk_share_est_lag1']
    assert set(core)<=set(ready.columns)
    save(obs,'monthly_observations_pretest.csv');save(ready,'monthly_features_asof_pretest.csv');save(ready[core],'monthly_features_core_pretest.csv')
    coverage=[];dictionary=[]
    for typ,df in [('observation_month',obs),('forecast_origin_month',ready)]:
        for c in df.columns:
            x=df[c].dropna();coverage.append({'table':typ,'feature':c,'months_nonmissing':len(x),'months_total':len(df),'coverage_pct':100*len(x)/len(df),'first_month':x.index.min(),'last_month':x.index.max()})
            orig=re.sub(r'_lag[12]$','',c);lag=0 if typ=='observation_month' else (2 if c.endswith('_lag2') else 1)
            if orig in p:source='IMF PortWatch';unit='share' if 'coverage' in orig or orig.endswith('_mom') else ('tonnes/day' if 'capacity' in orig else 'vessels/day');note='Full-month observations only for traffic; capacity is estimated carrying capacity, not actual urea cargo.'
            elif orig in trade:source='UN Comtrade HS 310210';unit='countries' if 'reporters_with' in orig else ('fraction' if orig.endswith('_mom') else 'tonnes');note='Missing trade is unknown; lag 2 is an assumed availability proxy, not verified historical publication dates. Partial GCC sum is diagnostic.'
            elif orig in event:source='Curated event registry';unit='flag' if 'coverage' in orig else ('tonnes' if 'tonnes' in orig else 'stories');note='Incomplete coverage; no observation is unknown, not zero. Not a production-ready predictor.'
            else:source='Fertilizer Daily';unit='status' if 'status' in orig else ('fraction' if 'share' in orig else ('flag' if 'parsed' in orig else 'count'));note='Source-specific estimate; chronological classifier; independent accuracy and archive completeness not established.'
            dictionary.append({'table':typ,'feature':c,'source':source,'unit':unit,'lag_months':lag,'core_candidate':typ=='forecast_origin_month' and c in core,'note':note})
    pd.DataFrame(coverage).to_csv(REPORT/'coverage_by_feature.csv',index=False,encoding='utf-8-sig');pd.DataFrame(dictionary).to_csv(OUT/'feature_dictionary.csv',index=False,encoding='utf-8-sig')
    groups={'PortWatch (two straits)':p[[r+'_n_dry_bulk_mean' for r in PORTS]].notna().all(axis=1),'China exports':trade.china_urea_export_tonnes.notna(),'India imports':trade.india_urea_import_tonnes.notna(),'Saudi exports':trade.saudi_arabia_urea_export_tonnes.notna(),'GCC all six':trade.gcc_export_tonnes_all6.notna(),'Registry (observed events)':e.groupby('month').size().reindex(CAL).notna(),'FD archive parsed':news.fd_archive_parsed.eq(1),'FD risk estimate':news.fd_risk_share_est.notna(),'Core as-of (all 15)':ready[core].notna().all(axis=1)}
    g=pd.DataFrame(groups,index=CAL);g.sum().rename('months').to_csv(REPORT/'coverage_by_block.csv',encoding='utf-8-sig')
    fig,ax=plt.subplots(figsize=(12,5));ax.imshow(g.T,aspect='auto',interpolation='nearest',cmap='Blues',vmin=0,vmax=1);ax.set_yticks(range(len(g.columns)),g.columns);ticks=np.arange(0,len(CAL),12);ax.set_xticks(ticks,[str(CAL[i].year) for i in ticks]);ax.set_title('Coverage by month (blue = available; white = missing)');fig.tight_layout();fig.savefig(REPORT/'coverage_timeline.png',dpi=150);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,4));ax.plot(news.index,news.fd_risk_share_est*100,marker='o',ms=3);ax.set(ylabel='Estimated risk share (%)',title='Fertilizer Daily — source-specific chronological estimate',ylim=(0,100));ax.grid(alpha=.2);fig.tight_layout();fig.savefig(REPORT/'fd_risk_share.png',dpi=150);plt.close(fig)
    assert obs.index.max()<CUT and ready.index.max()<CUT and len(obs)==165 and len(ready)==165
    assert ready.china_urea_export_tonnes_lag2.equals(trade.china_urea_export_tonnes.shift(2))
    assert ready.hormuz_n_dry_bulk_mean_lag1.equals(p.hormuz_n_dry_bulk_mean.shift(1))
    assert ready.registry_india_tender_stories_observed_lag1.equals(event.registry_india_tender_stories_observed.shift(1))
    assert not (ready[core].select_dtypes('number').abs()==np.inf).any().any()
    print(g.sum().to_string());print('shape obs/as-of/core:',obs.shape,ready.shape,ready[core].shape);print('headlines/stories',len(n),len(s));print('news coverage first estimate',news.fd_risk_share_est.first_valid_index());print('all core rows',ready[core].dropna().index.tolist());print('news risk latest',news.fd_risk_share_est.dropna().tail());print('Validation assertions passed.')
    return obs,ready,ready[core],g

if __name__=='__main__':build()
