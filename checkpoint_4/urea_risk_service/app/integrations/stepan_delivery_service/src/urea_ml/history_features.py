"""As-of monthly trade-charge features.  Never use the query month's label.
The assumed availability lag is two calendar months, not release-vintage data.
"""
from collections import defaultdict
import numpy as np
import pandas as pd

TARGET = "cost_usd_per_t"
KEYS = ["origin_code", "dest_code"]
REGIONS = ["origin_region", "dest_region"]
LAGS = (2, 3, 6, 12)
WINDOWS = (3, 6, 12, 24)
FEATURES = ["hist_anchor12", "hist_last", "hist_age", "hist_count_all", "hist_fallback_level"]
FEATURES += [f"hist_lag{k}" for k in LAGS] + [f"hist_lag{k}_missing" for k in LAGS]
FEATURES += [f"hist_median{k}" for k in WINDOWS] + [f"hist_count{k}" for k in WINDOWS]
FEATURES += ["hist_trend3_12", "hist_volatility12", "hist_global12", "hist_region12"]

def prepare(df):
    df = df.copy()
    df["month"] = df.month.astype(str)
    for k in KEYS + REGIONS:
        df[k] = df[k].astype(str)
    return df.sort_values(["month", "observation_id"]).reset_index(drop=True)

def _month(s):
    return pd.PeriodIndex(s, freq="M").asi8

def _series(d, keys):
    result = {}
    if d.empty: return result
    for key, g in d.groupby(keys, sort=False):
        if not isinstance(key, tuple): key = (key,)
        g = g.sort_values("_m")
        result[key] = (g._m.to_numpy(), g[TARGET].to_numpy(dtype=float))
    return result

def _past(s, cutoff, n=None):
    if s is None: return np.array([]), np.array([])
    m, v = s
    end = np.searchsorted(m, cutoff, side="right")
    start = 0 if n is None else np.searchsorted(m, cutoff-n+1)
    return m[start:end], v[start:end]

def _median(v, minimum=3):
    return float(np.median(v)) if len(v)>=minimum else np.nan

def _first(*v):
    return next((float(x) for x in v if np.isfinite(x)), np.nan)

def add_history_features(queries, history):
    """Queries may contain labels for evaluation; they are never read here.
    History rows must be unique at country-pair/month level. The same function
    can be called for a live query and earlier data, or on a retrospective panel.
    """
    hist = prepare(history)
    if hist.duplicated(KEYS+["month"]).any():
        raise ValueError("Duplicate historical pair/month")
    if not np.isfinite(hist[TARGET]).all() or (hist[TARGET]<=0).any():
        raise ValueError("Invalid history targets")
    hist["_m"] = _month(hist.month)
    pairs = _series(hist, KEYS)
    regions = _series(hist, REGIONS)
    global_s = (hist._m.to_numpy(), hist[TARGET].to_numpy(dtype=float))
    rows = []
    for r, m in zip(queries.itertuples(index=False), _month(queries.month)):
        c = m-2
        pair = pairs.get((str(r.origin_code),str(r.dest_code)))
        region = regions.get((str(r.origin_region),str(r.dest_region)))
        pm,pv = _past(pair,c)
        _,rv = _past(region,c)
        _,gv = _past(global_s,c)
        _,g12 = _past(global_s,c,12)
        _,r12 = _past(region,c,12)
        _,p12 = _past(pair,c,12)
        candidates = [_median(p12),_median(pv),_median(r12),_median(rv),
                      _median(g12,1),_median(gv,1)]
        anchor = _first(*candidates)
        level = next((i for i,x in enumerate(candidates) if np.isfinite(x)),6)
        row = dict(hist_anchor12=anchor,
                   hist_last=float(pv[-1]) if len(pv) else anchor,
                   hist_age=int(m-pm[-1]) if len(pm) else 999,
                   hist_count_all=len(pv),hist_fallback_level=level)
        for k in LAGS:
            value = pv[pm==m-k]
            row[f"hist_lag{k}"] = float(value[0]) if len(value) else anchor
            row[f"hist_lag{k}_missing"] = int(len(value)==0)
        for k in WINDOWS:
            _, v = _past(pair,c,k)
            row[f"hist_count{k}"] = len(v)
            row[f"hist_median{k}"] = _first(_median(v),anchor)
        row["hist_trend3_12"] = (row["hist_median3"]/anchor-1) if anchor>0 else np.nan
        row["hist_volatility12"] = float(np.std(p12)) if len(p12)>=3 else 0.
        row["hist_global12"] = _first(_median(g12,1),_median(gv,1))
        row["hist_region12"] = _first(_median(r12),_median(rv),row["hist_global12"])
        rows.append(row)
    result = queries.copy()
    features = pd.DataFrame(rows,index=queries.index,columns=FEATURES)
    if set(FEATURES)&set(queries.columns):
        result = result.drop(columns=FEATURES)
    return pd.concat([result,features],axis=1)
