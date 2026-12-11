from pathlib import Path
import pandas as pd
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
CUT=pd.Timestamp('2023-10-01')
CAL=pd.date_range('2010-01-01','2023-09-01',freq='MS',name='date')
def build():
    p=pd.read_csv(ROOT/'data/raw/portwatch_daily_pretest.csv',parse_dates=['date'])
    assert p.date.max()<CUT and not p.duplicated(['date','portid']).any()
    p['month']=p.date.dt.to_period('M').dt.to_timestamp()
    out=pd.DataFrame(index=CAL)
    ports={'chokepoint4':'bab_el_mandeb','chokepoint6':'hormuz'}
    for key,route in ports.items():
        g=p[p.portid.eq(key)].groupby('month')
        for k in ['n_dry_bulk','capacity_dry_bulk']:
            out[route+'_'+k+'_mean']=g[k].mean().reindex(CAL)
        days=g.date.nunique().reindex(CAL)
        out[route+'_coverage_share']=days/CAL.days_in_month
    saved=pd.read_csv(ROOT/'data/raw/transport_features_pretest.csv',parse_dates=['date']).set_index('date')
    out=out[saved.columns]
    # Archived input rounds monthly means, so compare with a small absolute tolerance.
    pd.testing.assert_frame_equal(out,saved,check_dtype=False,check_freq=False,rtol=1e-6,atol=1e-6)
    print('PortWatch monthly aggregation verified:',len(p),'daily rows;',out.dropna(how='all').shape[0],'months')
    return out
if __name__=='__main__':build()
