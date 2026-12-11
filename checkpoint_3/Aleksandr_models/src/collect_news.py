"""Collect public monthly archive metadata; no paywall bypass or full-text storage."""
import argparse, csv, re, time
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from datetime import date
import requests
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
CUTOFF='2023-10-01'
BASE='https://www.fertilizerdaily.com/sitemap/'
FIELDS=['published_date','source','url','text','text_kind','archive_url']
def canonical(url):
    p=urlsplit(url)
    host=p.netloc.lower().removeprefix('www.')
    return urlunsplit(('https',host,p.path.rstrip('/'),'',''))

def parse_archive(html, archive_url, month):
    soup=BeautifulSoup(html,'html.parser'); result={}
    for a in soup.find_all('a',href=True):
        url=urljoin(archive_url,a['href']); p=urlsplit(url)
        if p.netloc.lower().removeprefix('www.')!='fertilizerdaily.com': continue
        # Historical listing links use YYYYMMDD-slug; match visible listing date too.
        m=re.match(r'^/(\d{4})(\d{2})(\d{2})-[^/]+/?$',p.path)
        if not m: continue
        try: d=date(*map(int,m.groups())).isoformat()
        except ValueError: continue
        if d[:7]!=month or d>=CUTOFF: continue
        title=' '.join(a.stripped_strings)
        if not title: continue
        # Date must be present in adjacent listing context; avoid recommended articles.
        parent=a.parent.get_text(' ',strip=True)
        prev=' '.join(str(x) for x in a.previous_siblings)
        if d not in parent and d not in prev: continue
        result[canonical(url)]={'published_date':d,'source':'Fertilizer Daily','url':url,'text':title,'text_kind':'archive_headline','archive_url':archive_url}
    return list(result.values())

def months(start,end):
    y,m=map(int,start.split('-')); ey,em=map(int,end.split('-'))
    if not (1<=m<=12 and 1<=em<=12): raise ValueError('Use YYYY-MM')
    while (y,m)<=(ey,em):
        yield f'{y:04d}-{m:02d}'; y,m=(y+1,1) if m==12 else (y,m+1)

def save(path,rows,fields):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)
    tmp.replace(path)

def collect(start,end,pause):
    raw=ROOT/'data/raw'; archive=raw/'archive_months'; archive.mkdir(parents=True,exist_ok=True)
    session=requests.Session(); session.headers['User-Agent']='FertilizerResearchStudent/1.0 (public archive metadata; low request rate)'
    log=[]; all_rows=[]
    for month in months(start,end):
        if month+'-01'>=CUTOFF: break
        u=BASE+month.replace('-','/')+'/'
        cache=archive/(month+'.csv'); status='ok_cached'; detail=''
        if cache.exists():
            with cache.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
        else:
            rows=[]; status='unknown'
            try:
                for attempt in range(3):
                    time.sleep(max(3,pause)); r=session.get(u,timeout=30)
                    if r.status_code==429 or r.status_code>=500:
                        if attempt==2: break
                        retry=r.headers.get('Retry-After',''); time.sleep(max(30*(2**attempt),int(retry) if retry.isdigit() else 0)); continue
                    break
                if r.status_code==200:
                    rows=parse_archive(r.text,u,month)
                    status='ok_parsed' if rows else 'empty_or_unrecognized'
                    if rows: save(cache,rows,FIELDS)
                else: status=f'http_{r.status_code}'
            except requests.RequestException as e: detail=str(e)[:250]; status='network_error'
        all_rows.extend(rows); log.append(dict(month=month,source='Fertilizer Daily',archive_url=u,status=status,articles=len(rows),detail=detail))
        print(month,status,len(rows),flush=True)
        # Save partial results after every month, including errors.
        save(raw/'news_archive.csv',all_rows,FIELDS)
        save(raw/'archive_coverage.csv',log,['month','source','archive_url','status','articles','detail'])
        if status in ('http_403','http_429','network_error'): print('Stopped to avoid repeated failed requests. Restart later.'); break
    return all_rows
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--start',default='2017-01'); ap.add_argument('--end',default='2023-09'); ap.add_argument('--pause',type=float,default=5)
    a=ap.parse_args(); collect(a.start,a.end,a.pause)
