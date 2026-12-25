"""Construct monthly model inputs for precomputed normal port corridors.

Uses project country-pair and regional metadata. No cargo mass or current
target is inserted; actual party-size effect is not learned.
"""
from pathlib import Path
import pandas as pd
import numpy as np
from .history_features import add_history_features
from .usda_features import add_usda_features

def route_metadata(root):
    root=Path(root)
    routes=pd.read_csv(root/"data/reference/sea_corridors/work/routepack/routes.csv")
    normal=routes[routes.scenario.eq("normal")].copy()
    a=pd.read_csv(root/"data/processed/unctad_route_year_reference.csv")
    cols=["route_id","origin_comtrade_code","dest_comtrade_code","origin_port_id","dest_port_id"]
    keys=a[cols].drop_duplicates()
    assert not keys.route_id.duplicated().any()
    return normal.merge(keys,on="route_id",validate="one_to_one").set_index("route_id")

def make_queries(route_ids, month, routes, macro, history, checked):
    """As-of M-2 query. Only for defined normal directed route IDs.
    Macro fallback holds the last known observation for at most one extra month,
    with explicit age/source month metadata. No future backfilling.
    """
    month=str(pd.Period(month,freq="M"));cut=pd.Period(month,freq="M")-2
    if len(set(route_ids))!=len(route_ids):raise ValueError("Duplicate route query")
    if not set(route_ids)<=set(routes.index):raise ValueError("Unsupported route")
    past=macro[macro.month.astype(str).le(str(cut))].sort_values("month")
    result=[]; vintage={}
    for col in macro.columns.difference(["month"]):
        valid=past[past[col].notna()]
        if valid.empty: raise ValueError(f"No historical macro value: {col}")
        last=valid.iloc[-1];delta=cut-pd.Period(last.month,freq="M")
        if delta.n>1:raise ValueError(f"Macro feature too stale: {col}")
        vintage[col]=str(last.month)
    for rid in route_ids:
        r=routes.loc[rid]
        row=dict(observation_id=f"query_{month}_{rid}",month=month,reference_route_id=rid,
                 origin_code=str(int(r.origin_comtrade_code)),dest_code=str(int(r.dest_comtrade_code)),
                 origin_region=str(r.origin_region),dest_region=str(r.dest_region),
                 distance_nm=float(r.distance_nm),month_of_year=int(month[5:7]))
        for col,last in vintage.items():
            row[col+"_lag2"]=float(past.loc[past.month.eq(last),col].iloc[-1])
        result.append(row)
    q=add_history_features(pd.DataFrame(result),history)
    q=add_usda_features(q,checked)
    if q.hist_anchor12.isna().any():raise ValueError("No previous target history")
    return q,vintage

def predict_frozen(model, manifest, q):
    """Artifact from evaluate_usda_ml; prevents accidentally using wrong inputs."""
    features=manifest["features"]
    x=q[features].copy()
    for c in ["origin_code","dest_code","origin_region","dest_region"]:x[c]=x[c].astype(str)
    out=np.exp(model.predict(x))
    if manifest["config"]["ratio"]:out*=q.hist_anchor12.to_numpy()
    if manifest["config"]["blend"]:
        alpha=manifest["config"]["blend"];out=(1-alpha)*out+alpha*q.hist_anchor12.to_numpy()
    if not np.isfinite(out).all() or (out<=0).any():raise ValueError("Invalid prediction")
    return out
