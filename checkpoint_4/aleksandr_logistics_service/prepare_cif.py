"""Convert monthly bilateral UN Comtrade import CSV (HS 310210) into CIF unit values.
Use importer-reported cifvalue, not primaryValue. No interpolation or synthetic data.
Default cutoff: September 2023, before the team's final holdout.
"""
import argparse
from pathlib import Path
import pandas as pd

# Comtrade reporter/partner codes. Country pairs match available port pairs.
DEST = {'BR':76,'IN':699,'US':842,'AU':36,'BE':56,'TH':764}
ORIGIN = {'QA':634,'SA':682,'OM':512,'EG':818,'RU':643}
ROOT = Path(__file__).resolve().parent

def _routes(path=ROOT/'data/reference/routes.csv'):
    r = pd.read_csv(path)
    r = r[['origin','dest']].drop_duplicates()
    r['reporterCode'] = r.dest.str.extract(r'\(([A-Z]{2})\)$')[0].map(DEST)
    r['partnerCode'] = r.origin.str.extract(r'\(([A-Z]{2})\)$')[0].map(ORIGIN)
    return r

def prepare(raw, start='2015-04', end='2023-09'):
    d = raw.copy()
    # Read as strings where needed: dates and customs aggregation codes.
    required = {'period','reporterCode','partnerCode','flowCode','cmdCode','netWgt','cifvalue'}
    missing = required-set(d)
    if missing: raise ValueError(f'Missing Comtrade columns: {sorted(missing)}')
    d['period'] = d.period.astype(str).str.strip()
    d = d[d.period.str.fullmatch(r'\d{6}')]
    d['date'] = pd.to_datetime(d.period,format='%Y%m',errors='coerce')
    d=d[(d.date>=pd.Period(start,'M').start_time)&(d.date<=pd.Period(end,'M').start_time)]
    d=d[(d.flowCode.astype(str).str.upper()=='M') & (d.cmdCode.astype(str)=='310210')]
    for col in ('partner2Code','motCode'):
        if col in d: d=d[pd.to_numeric(d[col],errors='coerce').eq(0)]
    if 'customsCode' in d: d=d[d.customsCode.astype(str).str.strip().eq('C00')]
    if 'aggrLevel' in d:
        level = pd.to_numeric(d.aggrLevel,errors='coerce')
        d=d[level.isna() | level.eq(6)]
    for col in ['reporterCode','partnerCode','netWgt','cifvalue']:
        d[col]=pd.to_numeric(d[col],errors='coerce')
    routes=_routes()
    d=d.merge(routes,on=['reporterCode','partnerCode'],how='inner')
    key=['date','origin','dest']
    flags=[c for c in ('isNetWgtEstimated','isReported','isAggregate') if c in d]
    cols=key+['netWgt','cifvalue']+flags
    d=d[cols].drop_duplicates()
    if d.duplicated(key).any():
        raise ValueError('Conflicting duplicate route-month rows; check aggregate filters; refusing to sum them')
    d['tonnes']=d.netWgt.where(d.netWgt>0)/1000
    d['cif_usd_t']=d.cifvalue.where((d.cifvalue>0)&(d.cifvalue<float('inf')))/d.tonnes.where(d.tonnes<float('inf'))
    d['reported']=True
    dates=pd.date_range(pd.Period(start,'M').start_time,pd.Period(end,'M').start_time,freq='MS')
    panel=routes[['origin','dest']].merge(pd.DataFrame({'date':dates}),how='cross')
    panel=panel.merge(d[key+['netWgt','cifvalue','tonnes','cif_usd_t','reported']+flags],on=key,how='left',validate='one_to_one')
    panel['reported']=panel.reported.eq(True)
    panel['low_volume_flag']=panel.tonnes.lt(100)&panel.tonnes.gt(0)
    return panel.sort_values(key).reset_index(drop=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('csv',nargs='+',type=Path)
    p.add_argument('--start',default='2015-04')
    p.add_argument('--end',default='2023-09')
    p.add_argument('--output',type=Path,default=ROOT/'data/market/route_cif_pretest.csv')
    a=p.parse_args()
    panel=prepare(pd.concat([pd.read_csv(x,encoding='utf-8-sig',dtype={'cmdCode':str,'period':str}) for x in a.csv],ignore_index=True),a.start,a.end)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    panel.to_csv(a.output,index=False)
    print(panel.groupby(['origin','dest']).cif_usd_t.agg(['count','size']).to_string())
    print('Valid CIF observations:',panel.cif_usd_t.notna().sum(),'of',len(panel))
