"""Monthly HS 310210 exports (GCC + China) and imports (India), pre-test only by default."""
import argparse, json, time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import pandas as pd
import requests
ROOT=Path(__file__).resolve().parents[1]
URL='https://comtradeapi.un.org/public/v1/preview/C/M/HS'
GCC={48:'Bahrain',414:'Kuwait',512:'Oman',634:'Qatar',682:'Saudi Arabia',784:'United Arab Emirates'}
COUNTRIES={**GCC,156:'China',699:'India'}
# Pace all HTTP requests, including retries. The public preview is rate-limited.
SESSION = requests.Session()
LAST_REQUEST = None
MIN_INTERVAL = 5.0
MAX_ATTEMPTS = 7

def retry_after_seconds(response):
    value = response.headers.get('Retry-After')
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0.0

def fetch(period,flow,codes):
    global LAST_REQUEST
    p=dict(period=period,flowCode=flow,reporterCode=','.join(map(str,codes)),cmdCode='310210',partnerCode=0,partner2Code=0,customsCode='C00',motCode=0,maxRecords=500)
    for i in range(MAX_ATTEMPTS):
        if LAST_REQUEST is not None:
            time.sleep(max(0.0, MIN_INTERVAL - (time.monotonic() - LAST_REQUEST)))
        LAST_REQUEST = time.monotonic()
        response = None
        try:
            response=SESSION.get(URL,params=p,timeout=60)
            if response.status_code == 429 or 500 <= response.status_code < 600:
                if i == MAX_ATTEMPTS-1:
                    raise RuntimeError(f'API still returns HTTP {response.status_code} for {period} {flow}. Stop; rerun later to resume saved cache.')
                delay = max(retry_after_seconds(response), min(300, 30 * 2**i))
                print(f'{period} {flow}: HTTP {response.status_code}. Retry in {delay:.0f} seconds ({i+1}/{MAX_ATTEMPTS-1}).', flush=True)
                time.sleep(delay)
                continue
            response.raise_for_status()
            d=response.json()
            if not isinstance(d.get('data'),list) or d.get('error'):
                raise ValueError(f'Invalid API response: {str(d)[:300]}')
            if len(d['data'])>=500 or (d.get('count') is not None and int(d['count'])>len(d['data'])):
                raise ValueError('Possible truncation; cache not written')
            print(f'{period} {flow}: OK, {len(d["data"])} records', flush=True)
            return d['data']
        except (requests.ConnectionError, requests.Timeout) as exc:
            if i == MAX_ATTEMPTS-1:
                raise RuntimeError(f'Network error for {period} {flow}; rerun to resume cache') from exc
            delay = min(300, 30 * 2**i)
            print(f'{period} {flow}: network error; retry in {delay} seconds', flush=True)
            time.sleep(delay)
    raise RuntimeError(f'Failed {period} {flow}; rerun to resume cache')
def main():
    a=argparse.ArgumentParser(); a.add_argument('--start',default='2010-01'); a.add_argument('--end',default='2023-09'); a=a.parse_args()
    cache=ROOT/'data/raw/comtrade_cache'; cache.mkdir(parents=True,exist_ok=True)
    records=[]
    for month in pd.period_range(a.start,a.end,freq='M'):
        period=month.strftime('%Y%m')
        for flow,codes in [('X',[*GCC,156]),('M',[699])]:
            file=cache/f'{period}_{flow}.json'
            if not file.exists():
                raw_data = fetch(period,flow,codes)
                tmp = file.with_suffix('.tmp')
                tmp.write_text(json.dumps(raw_data), encoding='utf-8')
                tmp.replace(file)
            else:
                print(f'{period} {flow}: cached', flush=True)
            raw=json.loads(file.read_text(encoding='utf-8')); found={}
            for r in raw:
                code=int(r['reporterCode'])
                if code not in codes or str(r.get('cmdCode'))!='310210' or str(r.get('period'))!=period or str(r.get('flowCode'))!=flow or int(r.get('partnerCode',-1))!=0: continue
                if code in found: raise ValueError(f'Duplicate {period} {flow} {code}')
                w=r.get('netWgt'); basis='netWgt'
                if w is None or (w==0 and (r.get('primaryValue') or 0)>0):
                    w=r.get('qty') if str(r.get('qtyUnitCode'))=='8' else None; basis='qty_kg'
                found[code]=(w,basis,r.get('isNetWgtEstimated'))
            for code in codes:
                w,basis,est=found.get(code,(None,None,None)); records.append(dict(date=month.start_time,country=COUNTRIES[code],reporter_code=code,flow=flow,tonnes=w/1000 if w is not None and w>=0 else None,weight_basis=basis,estimated=est,reported=code in found))
    data=pd.DataFrame(records)
    output = ROOT/'data/raw/comtrade_urea_monthly.csv'
    tmp = output.with_suffix('.tmp')
    data.to_csv(tmp,index=False)
    tmp.replace(output)
    print('Saved',len(data),'country-month rows. Missing reports are not zero.')
if __name__=='__main__': main()
