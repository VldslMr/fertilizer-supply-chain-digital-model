"""Dedup, provisional story matching and reproducible sample; no automatic gold labels."""
from pathlib import Path
import argparse, hashlib, re
import pandas as pd
from difflib import SequenceMatcher
from collect_news import ROOT,canonical,CUTOFF

TOPICS={
 'shipping_risk':r'\b(insurance|war risk|shipping|strait|hormuz|suez|mandeb|freight|port|vessel|tanker|пролив\w*|страхов\w*)\b',
 'india_tender':r'\b(india|indian|nfl|ipl|rcf|инди\w*)\b.*\b(tender|purchase|procure\w*|тендер\w*|закуп\w*)\b|\b(tender|purchase|procure\w*)\b.*\b(india|indian)\b',
 'export_policy':r'\b(export\w*|экспорт\w*)\b.*\b(ban\w*|quota\w*|restrict\w*|duty|duties|tax\w*|inspection\w*|квот\w*|пошлин\w*|запрет\w*)\b|\b(ban\w*|quota\w*|restrict\w*|duty|duties|tax\w*|inspection\w*)\b.*\bexport\w*\b',
 'plant':r'\b(plant|production|ammonia|factory|завод\w*|аммиак\w*)\b.*\b(halt\w*|cut\w*|repair\w*|suspend\w*|shutdown|restart\w*|maintenance|ремонт\w*)\b|\b(halt\w*|repair\w*|suspend\w*|restart\w*)\b.*\b(plant|production|ammonia)\b',
 'market':r'\b(urea|fertili[sz]er\w*|ammonia|карбамид\w*|удобрени\w*)\b'}
def hint(s):
    s=s.lower()
    return next((k for k,p in TOPICS.items() if re.search(p,s)), 'other')
def norm(s): return ' '.join(re.findall(r'\w+',s.casefold()))
def ident(s): return hashlib.sha256(s.encode()).hexdigest()[:16]
def prepare(paths):
    df=pd.concat([pd.read_csv(p,dtype=str).fillna('') for p in paths],ignore_index=True)
    df['published_date']=pd.to_datetime(df.published_date,errors='coerce')
    df=df[df.published_date.notna()&(df.published_date<pd.Timestamp(CUTOFF))&(df.published_date>=pd.Timestamp('2010-01-01'))].copy()
    df=df[df.url.str.startswith(('http://','https://')) & df.text.str.strip().ne('')].copy()
    df['url_key']=df.url.map(canonical); df['article_id']=df.url_key.map(ident)
    df=df.sort_values(['published_date','url_key']).drop_duplicates('url_key').reset_index(drop=True)
    df['topic_hint']=df.text.map(hint)
    reps=[]; ids=[]; score=[]
    for r in df.itertuples():
        txt=norm(r.text); words=set(txt.split()); best=None; best_s=0
        for t,old,old_words,story in reversed(reps):
            if (r.published_date-t).days>7: break
            if len(words&old_words)<3: continue
            j=len(words&old_words)/max(1,len(words|old_words)); sim=SequenceMatcher(None,txt,old).ratio()
            if (j>=.60 or sim>=.86) and max(j,sim)>best_s: best,best_s=story,max(j,sim)
        if best is None:
            best='S'+r.article_id; reps.append((r.published_date,txt,words,best))
        ids.append(best); score.append(round(best_s,3))
    df['candidate_story_id']=ids; df['match_score']=score
    return df

def sample(df,n=350):
    # Spread labels across years and topic hints; one representative per proposed story.
    pool=df.drop_duplicates('candidate_story_id').copy(); pool['year']=pool.published_date.dt.year
    groups=[g.sample(frac=1,random_state=42).index.tolist() for _,g in pool.groupby(['year','topic_hint'],sort=True)]
    chosen=[]
    while groups and len(chosen)<n:
        remaining=[]
        for g in groups:
            if len(chosen)>=n: break
            chosen.append(g.pop())
            if g: remaining.append(g)
        groups=remaining
    selected=pool.loc[chosen].copy().sort_values(['published_date','article_id'])
    for c in ['relevant','event_type','risk_flag','country','volume_tonnes','volume_scope','market_known_date','confirmed_story_id','reviewer','review_notes']: selected[c]=''
    return selected.drop(columns=['year','url_key'])

def run(paths,n):
    df=prepare(paths); out=ROOT/'data/processed'; out.mkdir(parents=True,exist_ok=True)
    df.to_csv(out/'news_candidates_pretest.csv',index=False,encoding='utf-8-sig')
    sm=sample(df,n); dest=out/'annotation_sample.csv'
    if dest.exists():
        old=pd.read_csv(dest,dtype=str).fillna(''); cols=['relevant','event_type','risk_flag','country','volume_tonnes','volume_scope','market_known_date','confirmed_story_id','reviewer','review_notes']
        if any(c in old and old[c].str.strip().ne('').any() for c in cols):
            dest=out/'annotation_sample_new.csv'; print('Existing annotations preserved; new sample saved separately.')
    sm.to_csv(dest,index=False,encoding='utf-8-sig'); print(f'{len(df)} articles; {df.candidate_story_id.nunique()} suggested stories; {len(sm)} annotation rows of target {n}')
    return df,sm
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--input',nargs='+',type=Path); ap.add_argument('--n',type=int,default=350); a=ap.parse_args()
    paths=a.input or ([ROOT/'data/raw/news_archive.csv'] if (ROOT/'data/raw/news_archive.csv').exists() else [ROOT/'data/raw/news_pilot.csv'])
    run(paths,a.n)
