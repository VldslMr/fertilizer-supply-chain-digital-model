"""Independent spot-rate diagnostics + December pricing snapshot.
Argus is not mixed into monthly customs labels. All comparable corridors retained,
with no duplication of a regional quote as independent country-pair evidence.
"""
from pathlib import Path
import sys,json,hashlib
import numpy as np,pandas as pd,joblib
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"scripts")]
from urea_ml.monthly_query import route_metadata,make_queries,predict_frozen
from urea_ml.usda_features import add_usda_features
from urea_ml.annual_anchor import AnnualAnchor,AVAILABLE_FROM
from improve_models import Config,ALL,FEATURE_SETS,fit,predict,train_set,prepare,add_history_features
from evaluate_usda_ml import CONFIGS
P=ROOT/"data/processed";O=ROOT/"reports/freight_ml";M=ROOT/"models/freight_ml"

def main():
    m=prepare(pd.read_csv(P/"ml_experiment_exact.csv"))
    a=pd.read_csv(P/"unctad_route_year_reference.csv")
    rt=pd.read_csv(ROOT/"data/reference/sea_corridors/work/routepack/routes.csv")
    cov=pd.read_csv(ROOT/"reports/unctad_annual/route_coverage.csv")
    routes=route_metadata(ROOT)
    macro=pd.read_csv(P/"macro_monthly.csv")
    u=pd.read_csv(P/"usda_grain_freight_monthly_checked.csv")
    quotes=pd.read_csv(ROOT/"data/raw/argus/argus_urea_freight_quotes_2023_2026.csv")
    quotes["candidate_project_route_ids"]=quotes.candidate_project_route_ids.fillna("")
    assert quotes.observation_id.is_unique
    engine=AnnualAnchor(m,a,rt)
    hist=add_usda_features(add_history_features(m,m),u)
    manifest=json.loads((M/"manifest.json").read_text())
    selected=CONFIGS[manifest["selected_ml"]]; base=ALL["cat_full_raw_weight24"]
    coverage=cov.set_index("route_id")
    annual_method=json.loads((ROOT/"reports/unctad_anchor/selection.json").read_text())["selection"]
    data=[]
    for month,g in quotes.groupby("month"):
        ids=sorted({rid for s in g.candidate_project_route_ids for rid in s.split(";") if rid})
        known=[rid for rid in ids if bool(coverage.loc[rid,"monthly_ml_covered"])]
        q,_=make_queries(known,month,routes,macro,m,u)
        cutoff=str(pd.Period(month,freq="M")-2)
        btrain=train_set(hist,base,cutoff)
        strain=train_set(hist,selected,cutoff)
        assert btrain.month.max()<=cutoff and strain.month.max()<=cutoff
        q["baseline_ml"]=predict(base,fit(base,btrain),q)
        q["selected_ml"]=predict(selected,fit(selected,strain),q)
        qm=q.set_index("reference_route_id")
        # No same-month labels are used; actual is only for the comparison report.
        actual=m[m.month.eq(month)].set_index("reference_route_id")
        for quote in g.itertuples(index=False):
            for rid in quote.candidate_project_route_ids.split(";"):
                if not rid:continue
                kind=coverage.loc[rid,"coverage_type"]
                item=dict(quote_id=quote.observation_id,report_date=quote.report_date,month=month,route_id=rid,
                          loading=quote.loading,destination=quote.destination,
                          quote_parcel_t=quote.parcel_t,quote_low_usd_t=quote.rate_low_usd_t,
                          quote_high_usd_t=quote.rate_high_usd_t,quote_mid_usd_t=quote.rate_mid_usd_t,
                          candidate_count=len(quote.candidate_project_route_ids.split(";")),
                          coverage=kind,training_cutoff=cutoff,source_url=quote.source_url,
                          baseline_ml_usd_t=np.nan,selected_ml_usd_t=np.nan,annual_proxy_usd_t=np.nan,
                          actual_customs_proxy_usd_t=np.nan)
                if rid in qm.index:
                    item["baseline_ml_usd_t"]=qm.loc[rid,"baseline_ml"]
                    item["selected_ml_usd_t"]=qm.loc[rid,"selected_ml"]
                    item["estimate_kind"]="monthly_ml_charge_proxy"
                elif kind=="annual_reference_only" and month>=AVAILABLE_FROM:
                    pred=engine.predict(rid,month)
                    if pred["status"]=="ok":item["annual_proxy_usd_t"]=pred[annual_method]
                    item["estimate_kind"]="annual_assisted_charge_proxy"
                else:
                    item["estimate_kind"]="no_comparable_asof_estimate"
                if rid in actual.index:
                    item["actual_customs_proxy_usd_t"]=actual.loc[rid,"cost_usd_per_t"]
                data.append(item)
    detail=pd.DataFrame(data)
    detail["selected_or_annual_proxy_usd_t"]=detail.selected_ml_usd_t.fillna(detail.annual_proxy_usd_t)
    detail.to_csv(O/"argus_route_comparisons.csv",index=False)
    # Aggregate candidate predictions once per published quote/date. A three-port
    # mapping is a median comparator, never 3 independent truth observations.
    def quote_summary(g):
        return pd.Series(dict(report_date=g.report_date.iloc[0],month=g.month.iloc[0],
            loading=g.loading.iloc[0],destination=g.destination.iloc[0],candidate_count=len(g),
            quote_low_usd_t=g.quote_low_usd_t.iloc[0],quote_high_usd_t=g.quote_high_usd_t.iloc[0],
            quote_mid_usd_t=g.quote_mid_usd_t.iloc[0],quote_parcel_t=g.quote_parcel_t.iloc[0],
            base_ml=g.baseline_ml_usd_t.median() if g.baseline_ml_usd_t.notna().any() else np.nan,
            new_ml=g.selected_ml_usd_t.median() if g.selected_ml_usd_t.notna().any() else np.nan,
            hybrid=g.selected_or_annual_proxy_usd_t.median() if g.selected_or_annual_proxy_usd_t.notna().any() else np.nan,
            customs_proxy=g.actual_customs_proxy_usd_t.median() if g.actual_customs_proxy_usd_t.notna().any() else np.nan))
    grouped=detail.groupby("quote_id",sort=False)[[c for c in detail.columns if c!="quote_id"]].apply(quote_summary).reset_index()
    grouped.to_csv(O/"argus_quote_comparisons.csv",index=False)
    rows=[]
    for key in ["base_ml","new_ml","hybrid","customs_proxy"]:
        tok=grouped[grouped[key].notna()]
        # 'gap' not accuracy: weekly spot vs monthly customs combined charge.
        within=tok[key].between(tok.quote_low_usd_t,tok.quote_high_usd_t)
        rows.append(dict(comparator=key,quote_count=len(tok),report_dates=tok.report_date.nunique(),
                         mean_abs_gap_usd_t=(tok[key]-tok.quote_mid_usd_t).abs().mean(),
                         signed_gap_usd_t=(tok[key]-tok.quote_mid_usd_t).mean(),
                         fraction_inside_published_spot_range=float(within.mean())))
    metrics=pd.DataFrame(rows);metrics.to_csv(O/"argus_benchmark_metrics.csv",index=False)
    print("ARGUS",len(quotes),"quote mappings",len(grouped),"details",len(detail))
    print(metrics.to_string(index=False),flush=True)
    # Route snapshot: statistical benchmark for normal scenario, plus historical
    # quote metadata including the one previously uncovered corridor.
    snapshot_month=manifest["asof_month"]; known=cov[cov.monthly_ml_covered].route_id.tolist()
    q,vintage=make_queries(known,snapshot_month,routes,macro,m,u)
    modelpath=M/"selected_dec2026.joblib"
    assert hashlib.sha256(modelpath.read_bytes()).hexdigest()==manifest["model_sha256"]
    q["model_rate"]=predict_frozen(joblib.load(modelpath),manifest,q)
    mq=q.set_index("reference_route_id")
    annual=pd.read_csv(P/"unctad_cold_route_estimates.csv").set_index("route_id")
    out=[]
    for r in cov.itertuples(index=False):
        rid=r.route_id
        relevant=quotes[quotes.candidate_project_route_ids.map(lambda s:rid in s.split(";"))].sort_values("report_date")
        item=dict(route_id=rid,origin_port_id=r.origin_port_id,dest_port_id=r.dest_port_id,
                  origin_country=r.origin_label,dest_country=r.destination_label,
                  snapshot_month=snapshot_month,distance_nm=float(routes.loc[rid,"distance_nm"]),
                  coverage=r.coverage_type,method="physical_cost_only",statistical_rate_usd_t=np.nan,
                  historical_argus_date="",historical_argus_low_usd_t=np.nan,historical_argus_high_usd_t=np.nan,
                  historical_argus_parcel_t=np.nan,historical_argus_url="",historical_argus_market="")
        if rid in mq.index:
            item["method"]=manifest["selected_ml"]
            item["statistical_rate_usd_t"]=mq.loc[rid,"model_rate"]
            item["statistical_scope"]="monthly_country_pair_customs_transport_charge_proxy"
        elif rid in annual.index:
            item["method"]="annual_assisted_"+str(annual.loc[rid,"selection_method"])
            item["statistical_rate_usd_t"]=float(annual.loc[rid,"selected_proxy_usd_per_t"])
            item["statistical_scope"]="experimental_annual_hs3102_adjusted_country_pair_proxy"
        else:item["statistical_scope"]="no_current_statistical_estimate"
        if len(relevant):
            last=relevant.iloc[-1]
            item.update(historical_argus_date=last.report_date,historical_argus_low_usd_t=last.rate_low_usd_t,
                        historical_argus_high_usd_t=last.rate_high_usd_t,historical_argus_parcel_t=last.parcel_t,
                        historical_argus_url=last.source_url,
                        historical_argus_market=f"{last.loading} -> {last.destination}")
        out.append(item)
    out=pd.DataFrame(out)
    assert len(out)==33 and out.route_id.is_unique and out.statistical_rate_usd_t.notna().sum()==30
    out.to_csv(P/"delivery_price_snapshot_2026_12.csv",index=False)
    (O/"snapshot_metadata.json").write_text(json.dumps({"snapshot_month":snapshot_month,
        "max_monthly_label_month":manifest["latest_allowed_label_month"],"macro_asof_months":vintage,
        "macro_fallback":"Some October commodity values unavailable: use September values, one extra month stale, not validated as a separate fallback policy.",
        "usda_lag_month":str(pd.Period(snapshot_month,freq="M")-2),
        "quote_use":"Only separate dated historical regional benchmarks. No extrapolation to current month, no exact port quote.",
        "price_estimate_scope":"Current-month retrospective statistical proxy, not actual spot/future quote",
        "distance_time":"Existing physical calculator; time not learned on observed voyages."},indent=2))
    print("SNAPSHOT",out.method.value_counts().to_dict(), "Argus references",out.historical_argus_date.ne("").sum(),flush=True)
if __name__=="__main__":main()
