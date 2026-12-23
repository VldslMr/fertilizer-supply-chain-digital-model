"""Exploratory direct freight-price model with Argus as target (only 9 dates).
Keep each quote as exactly one regional-market target. Chronological date blocks,
not random rows. Never turn it into 33 port-pair direct freight labels.
"""
from pathlib import Path
import sys,json
import numpy as np,pandas as pd
from sklearn.linear_model import Ridge
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from urea_ml.usda_features import monthly_features,LEVEL
O=ROOT/"reports/freight_ml"
def main():
    q=pd.read_csv(ROOT/"data/raw/argus/argus_urea_freight_quotes_2023_2026.csv")
    f=monthly_features(pd.read_csv(ROOT/"data/processed/usda_grain_freight_monthly_checked.csv")).set_index("month")
    q["lane"]=q.loading+" -> "+q.destination
    q["grain_log_market"]=q.month.map(f[LEVEL[0]])
    assert q.grain_log_market.notna().all()
    q=q.sort_values(["lane","report_date"])
    for c in ["rate_mid_usd_t","grain_log_market","report_date"]:
        q["prev_"+c]=q.groupby("lane")[c].shift()
    q=q[q.prev_rate_mid_usd_t.notna()].copy()
    q["x"]=q.grain_log_market-q.prev_grain_log_market
    q["y"]=np.log(q.rate_mid_usd_t/q.prev_rate_mid_usd_t)
    # Date aggregate for ML fit: high dependence across 14 corridors on each date.
    # Ridge without intercept estimates sensitivity to the grain market over time,
    # with zero sensitivity until at least 3 prior quote transitions exist.
    q["last_quote"]=q.prev_rate_mid_usd_t
    q["usda_full"]=q.prev_rate_mid_usd_t*np.exp(q.x)
    q["usda_half"]=q.prev_rate_mid_usd_t*np.exp(.5*q.x)
    q["ridge_log_change"]=np.nan;q["ridge_coefficient"]=np.nan
    ds=q.groupby("report_date")[["x","y"]].median().sort_index()
    for date in ds.index:
        train=ds[ds.index<date]
        coef=0.0
        if len(train)>=3:
            model=Ridge(alpha=0.1,fit_intercept=False).fit(train[["x"]],train.y)
            coef=float(model.coef_[0])
        mask=q.report_date.eq(date)
        q.loc[mask,"ridge_log_change"]=q.loc[mask,"prev_rate_mid_usd_t"]*np.exp(coef*q.loc[mask,"x"])
        q.loc[mask,"ridge_coefficient"]=coef
    methods=["last_quote","usda_full","usda_half","ridge_log_change"]
    q["split"]=np.where(q.report_date.lt("2025-11-01"),"calibration","evaluation")
    res=[]
    for split,g in q.groupby("split"):
        for method in methods:
            err=(g[method]-g.rate_mid_usd_t).abs()
            res.append(dict(split=split,method=method,quote_rows=len(g),independent_date_blocks=g.report_date.nunique(),
                            mae_usd_t=err.mean(),wape_pct=100*err.sum()/g.rate_mid_usd_t.sum()))
    metrics=pd.DataFrame(res)
    chosen=metrics[metrics.split.eq("calibration")].sort_values("mae_usd_t").iloc[0].method
    q["selected_prediction"]=q[chosen]
    q.to_csv(O/"argus_direct_pilot_predictions.csv",index=False)
    metrics.to_csv(O/"argus_direct_pilot_metrics.csv",index=False)
    (O/"argus_direct_pilot_selection.json").write_text(json.dumps({
        "selected_method":chosen,"selection":"six prior date blocks, evaluation on November 2025 and February 2026 only",
        "scope":"Actual regional market assessments (midpoint); nine sparse dates, not a production model, no port mapping labels",
        "deployed":False,"reason":"Only two later quote dates and latest quote Feb 2026; no validated current-month estimate from Argus alone"},indent=2))
    print(metrics.to_string(index=False));print("SELECTED",chosen)
if __name__=="__main__":main()
