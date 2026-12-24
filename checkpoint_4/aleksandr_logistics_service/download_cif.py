"""Monthly bilateral CIF observations from the official keyless UN Comtrade API.

By default requests pre-holdout months (through 2023-09). Explicit post-cutoff refresh uses a separate directory and manifest.
Cache is per month; successful requests (even empty) are saved separately.
If interrupted or rate-limited, run again with the same output directory.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
import pandas as pd
from prepare_cif import prepare, DEST, ORIGIN

URL = 'https://comtradeapi.un.org/public/v1/preview/C/M/HS'
ROOT = Path(__file__).resolve().parent
LIMIT = 500
CUTOFF = pd.Period('2023-09',freq='M')
FIELDS = ['period','reporterCode','partnerCode','flowCode','cmdCode','netWgt','cifvalue',
          'partner2Code','motCode','customsCode','aggrLevel','isNetWgtEstimated','isReported','isAggregate']

def query(month):
    return dict(period=month,flowCode='M',reporterCode=','.join(map(str,DEST.values())),
                partnerCode=','.join(map(str,ORIGIN.values())),cmdCode='310210',
                partner2Code=0,customsCode='C00',motCode=0,maxRecords=LIMIT)

def validate_response(obj, month):
    if not isinstance(obj,dict) or obj.get('error') or not isinstance(obj.get('data'),list):
        raise ValueError(f'Invalid response for {month}: {str(obj)[:250]}')
    rows=obj['data']
    if len(rows)>=LIMIT or (obj.get('count') is not None and int(obj['count'])>len(rows)):
        raise ValueError(f'Possible truncated response for {month}; stopping instead of saving incomplete data')
    for r in rows:
        try:
            valid = (str(r['period'])==month and r['flowCode']=='M' and str(r['cmdCode'])=='310210'
                     and int(r['reporterCode']) in DEST.values() and int(r['partnerCode']) in ORIGIN.values())
        except (KeyError,ValueError,TypeError):
            valid=False
        if not valid:
            raise ValueError(f'Unexpected record in {month}, verify API filters: {str(r)[:250]}')
        if 'netWgt' not in r or 'cifvalue' not in r:
            raise ValueError('API returned no netWgt or cifvalue field; cannot infer CIF from other value')
    return rows

def retry_seconds(headers, default):
    value=headers.get('Retry-After') if headers else None
    if not value: return default
    try: return max(default,float(value))
    except ValueError:
        try: return max(default,(parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError): return default

def fetch(month, interval=6, retries=4):
    req=Request(URL+'?'+urlencode(query(month)),headers={'Accept':'application/json','User-Agent':'urea-academic-project/1.0'})
    for attempt in range(retries):
        time.sleep(interval)
        try:
            with urlopen(req,timeout=60) as response:
                obj=json.loads(response.read())
            return validate_response(obj,month)
        except HTTPError as exc:
            if exc.code not in [429,500,502,503,504] or attempt==retries-1: raise
            delay=retry_seconds(exc.headers,30*2**attempt)
            if delay>300: raise RuntimeError(f'API asks to wait {delay:.0f} seconds; resume later') from exc
            print(f'{month}: HTTP {exc.code}; retry in {delay:.0f}s',flush=True)
            time.sleep(delay)
        except (URLError,TimeoutError) as exc:
            if attempt==retries-1: raise
            delay=20*2**attempt
            print(f'{month}: network problem; retry in {delay}s',flush=True)
            time.sleep(delay)
    raise RuntimeError('Request failed')

def write_atomic(path,obj):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8')
    tmp.replace(path)

def export_cache(output, months, start, end):
    rows=[]; done=[]
    for month in months:
        f=output/'cache'/f'{month}.json'
        if not f.exists(): continue
        saved=json.loads(f.read_text(encoding='utf-8'))
        rows.extend(validate_response(saved,month)); done.append(month)
    raw=pd.DataFrame(rows) if rows else pd.DataFrame(columns=FIELDS)
    raw.to_csv(output/'comtrade_cif_raw.csv',index=False)
    panel=prepare(raw,start,end)
    panel['api_month_downloaded']=panel.date.dt.strftime('%Y%m').isin(done)
    posttest=pd.Period(start,'M')>CUTOFF
    panel.to_csv(output/('route_cif_posttest.csv' if posttest else 'route_cif_pretest.csv'),index=False)
    coverage=panel.groupby(['origin','dest'],as_index=False).agg(
        planned_months=('date','size'), downloaded_months=('api_month_downloaded','sum'),
        reported_months=('reported','sum'), valid_cif_months=('cif_usd_t','count'),
        low_volume_months=('low_volume_flag','sum'), median_cif_usd_t=('cif_usd_t','median'))
    coverage['valid_share_downloaded']=coverage.valid_cif_months/coverage.downloaded_months.where(coverage.downloaded_months>0)
    coverage.to_csv(output/'coverage_by_route.csv',index=False)
    manifest={'data_source':URL, 'start':start,'end':end,'query_count':len(months),
              'completed_months':done,'raw_rows':len(raw),'valid_cif_rows':int(panel.cif_usd_t.notna().sum()),
              'all_downloaded':len(done)==len(months),'holdout_excluded':not posttest}
    write_atomic(output/'download_status.json',manifest)
    return manifest

def download(output, start='2015-04', end='2023-09', interval=6, max_months=None, *, allow_holdout=False, refresh_recent=0):
    start_month,end_month=pd.Period(start,'M'),pd.Period(end,'M')
    if end_month>CUTOFF:
        if not allow_holdout or start_month<=CUTOFF:
            raise ValueError('Post-cutoff data require --allow-holdout and start >= 2023-10; use a separate output directory')
        if Path(output).resolve()==(ROOT/'data/cif_download').resolve():
            raise ValueError('Do not overwrite the frozen pretest directory')
        if (Path(output)/'route_cif_pretest.csv').exists():
            raise ValueError('Refusing to overwrite an existing pretest directory')
    if pd.Period(start,'M')>pd.Period(end,'M'): raise ValueError('Start after end')
    if interval<5: raise ValueError('Minimum API pause is 5 seconds')
    if refresh_recent<0 or (refresh_recent and not (allow_holdout and start_month>CUTOFF)):
        raise ValueError('refresh_recent is allowed only in the separate post-cutoff cache')
    output=Path(output); (output/'cache').mkdir(parents=True,exist_ok=True)
    months=[m.strftime('%Y%m') for m in pd.period_range(start,end,freq='M')]
    new=0
    refresh=set(months[-refresh_recent:]) if refresh_recent else set()
    try:
        for i,month in enumerate(months,1):
            path=output/'cache'/f'{month}.json'
            if path.exists() and month not in refresh:
                validate_response(json.loads(path.read_text(encoding='utf-8')),month)
                print(f'[{i}/{len(months)}] {month}: cached',flush=True); continue
            if max_months is not None and new>=max_months: break
            rows=fetch(month,interval=interval)
            write_atomic(path,{'data':rows,'count':len(rows),'error':'','fetched_at_utc':datetime.now(timezone.utc).isoformat(),'query':query(month)})
            print(f'[{i}/{len(months)}] {month}: {len(rows)} rows',flush=True); new+=1
    finally:
        manifest=export_cache(output,months,start,end)
        print(json.dumps(manifest,ensure_ascii=False,indent=2),flush=True)
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--start',default='2015-04'); p.add_argument('--end',default='2023-09')
    p.add_argument('--output',type=Path,default=ROOT/'data/cif_download')
    p.add_argument('--interval',type=float,default=6)
    p.add_argument('--refresh-recent',type=int,default=0,help='Re-fetch the last N post-cutoff months; prior cache stays until a valid new response')
    p.add_argument('--allow-holdout',action='store_true',help='Explicitly download post-cutoff evaluation data into a separate directory')
    p.add_argument('--max-months',type=int,default=None,help='Limit new requests for testing or partial progress')
    a=p.parse_args()
    download(a.output,a.start,a.end,a.interval,a.max_months,allow_holdout=a.allow_holdout,refresh_recent=a.refresh_recent)
