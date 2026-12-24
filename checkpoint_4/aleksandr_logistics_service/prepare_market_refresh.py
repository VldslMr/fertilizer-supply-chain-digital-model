"""Rebuild operational market CSVs without changing frozen CP4 inputs.

New observations must be explicitly published; no interpolation or assumed
future price. Source release CSV(s) are in data/market_refresh.
"""
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'
def build():
    out=DATA/'market_refresh'
    base=pd.read_csv(DATA/'market/prices_2009_monthly.csv')
    new=pd.concat([pd.read_csv(x) for x in sorted(out.glob('pink_sheet_*_release.csv'))],ignore_index=True)
    if list(base)!=list(new) or new.date.min()<=base.date.max() or new.date.duplicated().any():
        raise ValueError('New Pink Sheet records must be nonoverlapping and match the original schema.')
    prices=pd.concat([base,new],ignore_index=True).sort_values('date')
    if len(pd.period_range(prices.date.min(),prices.date.max(),freq='M'))!=len(prices):
        raise ValueError('Missing or duplicated monthly price rows')
    prices.to_csv(out/'prices_2009_monthly_updated.csv',index=False)
    prices[['date','brent']].to_csv(out/'brent_monthly_updated.csv',index=False)
    w=pd.read_csv(DATA/'market/transport_features_pretest.csv')
    nw=pd.read_csv(DATA/'portwatch_refresh/data/processed/portwatch_hormuz_bab_monthly.csv')
    if nw.date.min()<=w.date.max() or nw.date.duplicated().any():
        raise ValueError('New PortWatch overlaps historical table.')
    merged=pd.concat([w,nw[w.columns]],ignore_index=True).sort_values('date')
    merged.to_csv(out/'transport_features_updated.csv',index=False)
    print(f'Pink Sheet {len(prices)} rows through {prices.date.max()}; PortWatch {len(merged)} monthly rows through {merged.date.max()}')
if __name__=='__main__':build()
