"""Client-facing estimator that combines the physical time model and rate snapshot.

No server network calls or retraining at request time. Statistical prices are
estimated monthly charges, not exact quote; the engineering estimate is kept
separate. Routes with no statistical rate use the existing engineering fallback.
"""
import csv
from pathlib import Path
import math

ROOT=Path(__file__).resolve().parents[2]
SNAPSHOT_MONTH="2026-12"

def estimate_delivery(origin_port_id, dest_port_id, cargo_t, scenario="normal",
                      estimate_month=SNAPSHOT_MONTH, *, root=ROOT, physical_calculator=None):
    if estimate_month!=SNAPSHOT_MONTH:
        raise ValueError(f"Only {SNAPSHOT_MONTH} statistical rate snapshot is available")
    if physical_calculator is None:
        if __package__ == "urea_ml":
            from logistics.calculator import calculate_delivery
        else:
            from ...baseline.urea_logistics_module.logistics.calculator import calculate_delivery
        physical_calculator=calculate_delivery
    # The validated physical function enforces valid port IDs, directed routes,
    # scenario and the supported full-ship parcel size. Do not invent new routes.
    phy=physical_calculator(origin_port_id,dest_port_id,cargo_t,scenario=scenario)
    origin=phy["origin_port_id"]; dest=phy["dest_port_id"]; n=phy["cargo_t"]
    with (Path(root)/"data/processed/delivery_price_snapshot_2026_12.csv").open(newline="",encoding="utf-8") as f:
        match=next((r for r in csv.DictReader(f) if r["origin_port_id"]==origin and r["dest_port_id"]==dest),None)
    if match is None:
        raise ValueError("Directed port pair is not supported in snapshot")
    stat=None;benchmark=None
    warnings=["Delivery time is a physical estimate, not a model trained on actual AIS voyage times.",
              "The engineering cost uses the historical rate snapshot, not today's ship/port quote.",
              "Does not include inland carriage or cargo purchase price.",
              "Public release: individual Argus benchmarks withheld; aggregate research metrics retained."]
    physical_total=phy["total_cost_usd"]
    if scenario=="normal" and match["statistical_rate_usd_t"]:
        rate=float(match["statistical_rate_usd_t"])
        if not math.isfinite(rate) or rate<=0:raise ValueError("Invalid snapshot rate")
        stat=dict(method=match["method"],coverage=match["coverage"],
                  scope=match["statistical_scope"],price_reference_month=estimate_month,
                  usd_per_t=round(rate,2),total_usd=round(rate*n,2),
                  is_observed_port_quote=False)
        warnings.append("Statistical total assumes multiplication of the monthly country-pair USD/t rate by the requested cargo. A parcel-size price effect was not learned.")
        if match["coverage"]=="annual_reference_only":
            warnings.append("Experimental HS3102 annual reference, adjusted by other monthly lanes; accuracy on this pair is unknown.")
        else:
            warnings.append("For December, some October commodity predictors are missing; September values were carried forward one extra month.")
    elif scenario!="normal":
        warnings.append("Statistical rates are not scenario-specific: engineering cost only for this scenario.")
    else:
        warnings.append("No current statistical rate: engineering calculation only.")
    if scenario=="normal" and match["historical_argus_date"]:
        benchmark=dict(report_date=match["historical_argus_date"],
                       market=match["historical_argus_market"],
                       parcel_t=float(match["historical_argus_parcel_t"]),
                       low_usd_t=float(match["historical_argus_low_usd_t"]),
                       high_usd_t=float(match["historical_argus_high_usd_t"]),
                       source_url=match["historical_argus_url"],
                       scope="Historical regional weekly market assessment, not an exact port rate or current price")
    return dict(route_id=phy["route_id"],origin_port_id=origin,dest_port_id=dest,
                origin_port_name=phy["origin_port_name"],dest_port_name=phy["dest_port_name"],
                distance_nm=phy["distance_nm"],cargo_t=n,scenario=scenario,
                delivery_days=phy["delivery_days"],time_breakdown=phy["time_breakdown"],
                estimated_cost_usd=stat["total_usd"] if stat else physical_total,
                estimated_cost_usd_per_t=stat["usd_per_t"] if stat else phy["cost_usd_per_t"],
                cost_basis=stat["scope"] if stat else "engineering_historical_rate_snapshot",
                cost_reference_month=estimate_month if stat else "2026-Q1",
                statistical_estimate=stat,
                physical_estimate=dict(total_cost_usd=physical_total,cost_usd_per_t=phy["cost_usd_per_t"],
                    freight_usd_per_t=phy["freight_usd_per_t"],rate_snapshot=phy["pricing"]["snapshot_id"],
                    price_period=phy["pricing"]["hire_period_start"]+" to "+phy["pricing"]["hire_period_end"],
                    vessel_class=phy["vessel_class"],cost_breakdown_usd=phy["cost_breakdown_usd"]),
                historical_argus_benchmark=benchmark,warnings=warnings)
