"""Route quote adapter for the CP4 service. Freight mechanics: Stepan Minakov (CP2)."""
from __future__ import annotations

from pathlib import Path
from math import isfinite
from datetime import date
import pandas as pd

try:
    from . import freight
except ImportError:
    import freight

DATA = Path(__file__).resolve().parent / "data"

def _number(value, name, *, positive=False):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number, not a boolean")
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not isfinite(x) or x < 0 or (positive and x == 0):
        raise ValueError(f"{name} must be finite and {'positive' if positive else 'nonnegative'}")
    return x

def list_routes() -> list[dict]:
    """Available route/scenario combinations; no market forecast is performed."""
    rows = freight.load_routes()
    return rows.to_dict("records")

def market_inputs(observation_month: str | date) -> dict:
    """Most recent common observed month <= requested month. Not a forecast.
    The caller must ensure the underlying monthly observations have been published.
    """
    month = pd.Period(observation_month, freq="M")
    bdi = pd.read_csv(DATA / "market/transport_cost_monthly.csv", parse_dates=["date"])
    brent = pd.read_csv(DATA / "market/brent_monthly.csv", parse_dates=["date"])
    merged = bdi[["date", "bdi_avg"]].merge(brent, on="date", validate="one_to_one").dropna()
    rows = merged.loc[merged.date <= month.start_time].sort_values("date")
    if rows.empty:
        raise ValueError("No BDI/Brent observations by the requested month")
    row = rows.iloc[-1]
    return {"market_month": row.date.date().isoformat(),
            "bdi": float(row.bdi_avg), "brent_usd_bbl": float(row.brent),
            "stale_months": month.ordinal - row.date.to_period("M").ordinal}

def updated_market_inputs(observation_month):
    """As-of market snapshot with separate real BDI and Brent observation dates."""
    t=pd.Period(observation_month,'M')
    b=pd.read_csv(DATA/'market/transport_cost_monthly.csv',parse_dates=['date'])
    br=pd.read_csv(DATA/'market_refresh/brent_monthly_updated.csv',parse_dates=['date'])
    b=b[b.date<=t.start_time].dropna(subset=['bdi_avg']).sort_values('date')
    br=br[br.date<=t.start_time].dropna(subset=['brent']).sort_values('date')
    if b.empty or br.empty:raise ValueError('No valid cost inputs by requested date')
    x,y=b.iloc[-1],br.iloc[-1]
    bm,rm=x.date.to_period('M'),y.date.to_period('M')
    return dict(market_month=min(bm,rm).start_time.date().isoformat(),
                bdi_month=bm.start_time.date().isoformat(),brent_month=rm.start_time.date().isoformat(),
                bdi=float(x.bdi_avg),brent_usd_bbl=float(y.brent),
                stale_months=max(t.ordinal-bm.ordinal,t.ordinal-rm.ordinal),
                source='Latest separately observed BDI and Brent; held fixed, not a freight forecast')

def quote_route(origin: str, dest: str, *, bdi: float, brent_usd_bbl: float,
                scenario: str = "normal", war_gulf_pct: float | None = None,
                war_red_sea_pct: float | None = None, extra_wait_days: float = 0,
                hormuz_closed: bool = False, cargo_insurance_usd_t: float | None = None) -> dict:
    """Estimated freight cost, USD/metric tonne, for a 47,000 t Supramax parcel.
    Insurance inputs are percentages of hull value per voyage, not fractions.
    Uses explicit conditions, not predictions of strait closures or freight rates.
    """
    if type(hormuz_closed) is not bool:
        raise ValueError("hormuz_closed must be a boolean")
    bdi = _number(bdi, "bdi", positive=True)
    brent = _number(brent_usd_bbl, "brent", positive=True)
    wait = _number(extra_wait_days, "extra_wait_days")
    if scenario not in ("normal", "no_red_sea"):
        raise ValueError("Unknown route scenario")
    routes = freight.load_routes()
    rows = routes[(routes.origin == origin) & (routes.dest == dest) & (routes.scenario == scenario)]
    if len(rows) != 1:
        raise KeyError(f"Unsupported route: {origin} -> {dest} ({scenario})")
    r = rows.iloc[0]
    via_gulf = bool(r.via_hormuz)
    via_red = bool(r.via_bab_el_mandeb)
    info = dict(origin=origin, dest=dest, scenario=scenario, distance_nm=int(r.distance_nm),
                via_hormuz=via_gulf, via_suez=bool(r.via_suez),
                via_bab_el_mandeb=via_red, via_cape=bool(r.via_cape))
    # Explicit optional values must be valid even when a route is blocked.
    gulf = _number(0 if war_gulf_pct is None else war_gulf_pct, "war_gulf_pct")
    red = _number(0 if war_red_sea_pct is None else war_red_sea_pct, "war_red_sea_pct")
    insurance = _number(0 if cargo_insurance_usd_t is None else cargo_insurance_usd_t, "cargo_insurance_usd_t")
    if hormuz_closed and via_gulf:
        return dict(**info, status="blocked", freight_usd_t=None, delivery_usd_t=None,
                    sea_days_one_way=None, round_trip_days=None, warnings=["Hormuz closure assumed: route unavailable; no fabricated freight quote"])
    if via_gulf and war_gulf_pct is None:
        raise ValueError("war_gulf_pct required for this route (explicit zero allowed)")
    if via_red and war_red_sea_pct is None:
        raise ValueError("war_red_sea_pct required for this route (explicit zero allowed)")
    vessel = freight.load_vessel("Supramax")
    parts = freight.voyage_cost(float(r.distance_nm), vessel, freight.tc_rate(bdi),
                                freight.bunker_price(brent), via_suez=bool(r.via_suez),
                                war_gulf_pct=gulf if via_gulf else 0,
                                war_red_sea_pct=red if via_red else 0, extra_wait_days=wait)
    warnings = ["Estimated CP2 freight formula; not a carrier quote.",
                "Fixed Supramax parcel and estimated fuel/charter/port parameters."]
    if cargo_insurance_usd_t is None:
        warnings.append("Separate cargo insurance not supplied; delivery is partial CIF cost estimate.")
    return dict(**info, status="estimated", parcel_t=float(vessel.parcel_t),
                sea_days_one_way=float(r.distance_nm)/(vessel.speed_kn*24),
                round_trip_days=float(parts["T_days"]), extra_wait_days=wait,
                hire_usd_t=float(parts["hire"]), fuel_usd_t=float(parts["fuel"]),
                fees_usd_t=float(parts["fees"]), hull_war_risk_usd_t=float(parts["war"]),
                freight_usd_t=float(parts["total"]), cargo_insurance_usd_t=insurance,
                delivery_usd_t=float(parts["total"])+insurance, warnings=warnings)

def netback(*, basis: str, p10: float, p50: float, p90: float,
            delivery_usd_t: float | None = None) -> dict:
    """Translate externally supplied price quantiles into a plant netback.
    FOB: do not subtract freight. CIF: subtract delivery cost exactly once.
    Result is conditional on a fixed freight cost; not a calibrated joint interval.
    """
    values = [_number(v,n) for v,n in zip([p10,p50,p90],["p10","p50","p90"])]
    if not values[0] <= values[1] <= values[2]:
        raise ValueError("Price quantiles must satisfy P10 <= P50 <= P90")
    if basis == "FOB":
        if delivery_usd_t is not None and _number(delivery_usd_t,"delivery_usd_t") != 0:
            raise ValueError("Do not deduct delivery from an FOB price")
        cost = 0.0
    elif basis == "CIF":
        if delivery_usd_t is None:
            raise ValueError("A valid delivery cost is required for CIF netback")
        cost = _number(delivery_usd_t, "delivery_usd_t")
    else:
        raise ValueError("basis must be FOB or CIF")
    return dict(basis=basis, p10_usd_t=values[0]-cost,
                p50_usd_t=values[1]-cost, p90_usd_t=values[2]-cost,
                delivery_usd_t=cost)

def monthly_netback(prices: list[dict], *, basis: str, quotes: dict[str, dict] | None = None) -> list[dict]:
    """Accept Lisa's price shape (as_of,target_month,horizon,p10,p50,p90).
    For CIF these MUST be independently sourced regional CIF forecasts, not Lisa's FOB.
    Quotes are keyed by target month ISO date. Missing/blocked routes fail explicitly.
    """
    if not prices or len(prices)>3:
        raise ValueError("Expected 1 to 3 price rows")
    output = []
    horizons = set()
    for row in prices:
        h = int(row["horizon"])
        target = pd.Period(row["target_month"],freq="M")
        asof = pd.Period(row["as_of"],freq="M")
        if h not in (1,2,3) or h in horizons or target != asof+h:
            raise ValueError("Invalid/duplicate horizon or inconsistent target month")
        horizons.add(h)
        key = target.start_time.date().isoformat()
        delivery = None
        if basis == "CIF":
            quote = (quotes or {}).get(key)
            if quote is None or quote.get("status") != "estimated":
                raise ValueError(f"Missing usable route quote for {key}")
            delivery = quote["delivery_usd_t"]
        out = netback(basis=basis,p10=row["p10"],p50=row["p50"],p90=row["p90"],delivery_usd_t=delivery)
        output.append(dict(as_of=asof.start_time.date().isoformat(),target_month=key,horizon=h,**out))
    return sorted(output,key=lambda x:x["horizon"])
