"""Optional adapter for the existing logistics calculator.

Price returned here is a country-pair monthly transport-charge proxy, not a
terminal/ship quotation. Duration is the existing physical calculation.
"""
from pathlib import Path
import math
import csv

ROOT = Path(__file__).resolve().parents[2]

def estimate_annual_delivery(origin_port_id, dest_port_id, cargo_t,
                             month="2026-12", scenario="normal", *,
                             root=ROOT, calculate=None):
    """Call from server after a valid route is selected.

    The current snapshot is December 2026 only. For unsupported statistical
    coverage return a status and None, never a made-up rate. The original
    calculator remains available for all its supported routes.
    """
    if not isinstance(origin_port_id,str) or not isinstance(dest_port_id,str):
        raise ValueError("Port IDs must be strings")
    origin, dest = origin_port_id.strip().upper(), dest_port_id.strip().upper()
    if not origin or not dest or origin == dest:
        raise ValueError("Distinct valid port IDs required")
    if isinstance(cargo_t,bool) or not isinstance(cargo_t,(int,float)) or not math.isfinite(cargo_t) or cargo_t<=0:
        raise ValueError("Positive finite cargo_t required")
    if month != "2026-12":
        raise ValueError("Annual-assisted rate snapshot currently available only for 2026-12")
    if scenario != "normal":
        raise ValueError("Annual-assisted pricing is not scenario-specific; normal only")
    with (Path(root)/"reports/unctad_annual/route_coverage.csv").open(newline="",encoding="utf-8") as f:
        pair = next((r for r in csv.DictReader(f) if r["origin_port_id"]==origin and r["dest_port_id"]==dest),None)
    if pair is None:
        raise ValueError("No supported directed route for these ports")
    with (Path(root)/"data/processed/unctad_cold_route_estimates.csv").open(newline="",encoding="utf-8") as f:
        row=next((r for r in csv.DictReader(f) if r["route_id"]==pair["route_id"] and r["month"]==month),None)
    result=dict(route_id=pair["route_id"],origin_port_id=origin,dest_port_id=dest,
                month=month,cargo_t=float(cargo_t),scenario=scenario,
                coverage=pair["coverage_type"],indicative_transport_charge_usd_per_t=None,
                indicative_transport_charge_total_usd=None)
    if calculate is not None:
        # Use the existing calculator to validate the supported single-vessel
        # parcel size and estimate loading, sailing, unloading, etc.
        physical=calculate(origin,dest,cargo_t,scenario=scenario)
        result["delivery_days"]=physical["delivery_days"]
        result["distance_nm"]=physical["distance_nm"]
        result["physical_cost_usd_historical_snapshot"]=physical["total_cost_usd"]
        result["physical_snapshot_id"]=physical["pricing"]["snapshot_id"]
    if row is None:
        result["status"]=("use_monthly_model" if pair["monthly_ml_covered"]=="True"
                          else "no_statistical_rate_available")
        return result
    rate=float(row["selected_proxy_usd_per_t"])
    result.update(status="annual_assisted_proxy",method=row["selection_method"],
                  indicative_transport_charge_usd_per_t=round(rate,2),
                  indicative_transport_charge_total_usd=round(rate*cargo_t,2),
                  historical_annual_hs3102_median_usd_per_t=float(row["annual_reference_median"]),
                  monthly_data_cutoff=row["monthly_cutoff"],market_donor_routes=int(row["donor_count"]),
                  warning="Experimental HS3102 country-pair estimate; multiplied by requested cargo for orientation only. Not a verified freight quote or a parcel-size-dependent price.")
    return result
