"""Causal monthly dry-bulk market covariates from USDA grain rates.

Lag is measured in calendar months. Anomalies and missing values stay NaN;
no backfill or extrapolation. This is a market proxy, not a urea tariff.
"""
import numpy as np
import pandas as pd

LEVEL = ["usda_log_market_lag2", "usda_log_gulf_pnw_ratio_lag2"]
TREND = ["usda_log_market_change3_lag2", "usda_log_market_change12_lag2"]

def monthly_features(checked):
    d=checked.copy()
    d["period"]=pd.PeriodIndex(d.month,freq="M")
    if d.period.duplicated().any(): raise ValueError("Duplicate USDA month")
    d=d.set_index("period").sort_index()
    d=d.reindex(pd.period_range(d.index.min(),d.index.max(),freq="M"))
    valid=d.quality_flag.eq("ok") & d.us_gulf_japan_usd_t.gt(0) & d.us_pnw_japan_usd_t.gt(0)
    a=np.log(d.us_gulf_japan_usd_t.where(valid))
    b=np.log(d.us_pnw_japan_usd_t.where(valid))
    idx=(a+b)/2
    # Build month-indexed feature table; current month needs values no later than M–2.
    # Extend calendar so M+1 and M+2 may use data already observed.
    out=pd.DataFrame(index=pd.period_range(d.index.min(),d.index.max()+2,freq="M"))
    out[LEVEL[0]]=idx.reindex(out.index).shift(2)
    out[LEVEL[1]]=(a-b).reindex(out.index).shift(2)
    out[TREND[0]]=idx.reindex(out.index).shift(2)-idx.reindex(out.index).shift(5)
    out[TREND[1]]=idx.reindex(out.index).shift(2)-idx.reindex(out.index).shift(14)
    out["usda_feature_asof_month"]=(out.index-2).astype(str)
    out["month"]=out.index.astype(str)
    return out.reset_index(drop=True)

def add_usda_features(df, checked):
    features=monthly_features(checked)
    out=df.drop(columns=LEVEL+TREND+["usda_feature_asof_month"],errors="ignore").merge(
        features,on="month",how="left",validate="many_to_one",sort=False)
    if len(out)!=len(df): raise AssertionError("USDA merge changed row count")
    return out
