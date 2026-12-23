"""Independent voyage estimator for a full-ship bulk urea shipment.

All monetary outputs are nominal USD for the selected rate snapshot.
No network call, Excel formula, or FastAPI dependency is needed.
"""
from __future__ import annotations

import math
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

from .database import DEFAULT_SNAPSHOT, connect

SCENARIOS = ("normal", "no_red_sea")
SETTINGS = (
    "stowage_m3_t", "dwt_reserve", "ballast_ratio", "weather_ratio",
    "min_cargo_t", "margin_ratio", "uncertainty_ratio", "suez_days",
    "straits_days", "straits_usd", "misc_usd", "benchmark_mass_tolerance",
)


class LogisticsError(ValueError):
    """Stable domain error, independent of HTTP."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _positive_number(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LogisticsError("INVALID_INPUT", f"{name} must be a number")
    try:
        number = float(value)
    except OverflowError as e:
        raise LogisticsError("INVALID_INPUT", f"{name} is too large") from e
    if not math.isfinite(number) or number < 0 or (number == 0 and not allow_zero):
        raise LogisticsError("INVALID_INPUT", f"{name} must be finite and {'nonnegative' if allow_zero else 'positive'}")
    return number


def _identifier(value: Any, field: str, *, uppercase: bool = True) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LogisticsError("INVALID_INPUT", f"{field} must be a non-empty string")
    return value.strip().upper() if uppercase else value.strip()


def _departure(value: date | str | None) -> str | None:
    if value is None:
        return None
    if type(value) is date:
        return value.isoformat()
    if isinstance(value, str):
        try:
            d = date.fromisoformat(value)
            if value != d.isoformat():
                raise ValueError
            return value
        except ValueError:
            pass
    raise LogisticsError("INVALID_INPUT", "departure_date must use YYYY-MM-DD")


def _require(row: sqlite3.Row | None, what: str) -> sqlite3.Row:
    if row is None:
        raise LogisticsError("DATA_UNAVAILABLE", f"Missing data: {what}")
    return row


def _settings(db: sqlite3.Connection, snapshot: str) -> dict[str, float]:
    result = {
        row["parameter"]: row["value"]
        for row in db.execute(
            "SELECT parameter, value FROM logistics_settings WHERE snapshot_id=?", (snapshot,)
        )
    }
    if any(key not in result for key in SETTINGS):
        raise LogisticsError("DATA_UNAVAILABLE", "Incomplete model settings")
    if any(not isinstance(result[k], (int, float)) or not math.isfinite(result[k]) or result[k] < 0 for k in SETTINGS):
        raise LogisticsError("DATA_UNAVAILABLE", "Invalid model settings")
    if (result["stowage_m3_t"] <= 0 or result["min_cargo_t"] <= 0
            or result["dwt_reserve"] >= 1 or result["margin_ratio"] >= 1
            or result["uncertainty_ratio"] > 1):
        raise LogisticsError("DATA_UNAVAILABLE", "Invalid model settings")
    return result


def _route_query() -> str:
    return """
        SELECT r.*, o.port_name AS origin_port_name, d.port_name AS dest_port_name,
               o.region_id AS origin_region_id, d.region_id AS dest_region_id,
               o.comtrade_country_code AS origin_comtrade_country_code,
               d.comtrade_country_code AS dest_comtrade_country_code,
               o.bunker_hub AS bunker_hub
        FROM logistics_routes r
        JOIN logistics_ports o ON r.origin_port_id=o.port_id
        JOIN logistics_ports d ON r.dest_port_id=d.port_id
    """


def list_routes(
    origin_region_id: str | None = None,
    dest_region_id: str | None = None,
    scenario: str | None = None,
    *,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return all supported directed pairs; optional filters for region selectors."""
    filters, values = [], []
    for field, column in (
        (origin_region_id, "o.region_id"), (dest_region_id, "d.region_id")
    ):
        if field is not None:
            filters.append(column + "=?")
            values.append(_identifier(field, column))
    if scenario is not None:
        if scenario not in SCENARIOS:
            raise LogisticsError("INVALID_INPUT", "Unknown scenario")
        filters.append("r.scenario=?")
        values.append(scenario)
    where = (" WHERE " + " AND ".join(filters)) if filters else ""
    with closing(connect(db_path)) as db:
        return [
            dict(row) for row in db.execute(
                _route_query() + where + " ORDER BY r.rank IS NULL, r.rank, r.route_id", values
            )
        ]


def list_ports(*, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Return the port selectors with internal identifiers and region mapping."""
    with closing(connect(db_path)) as db:
        return [dict(row) for row in db.execute(
            """SELECT p.*, r.region_name FROM logistics_ports p
               JOIN logistics_regions r USING(region_id) ORDER BY p.region_id,p.port_id"""
        )]


def list_origins(
    scenario: str | None = None,
    *,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Only departure ports with at least one precomputed outgoing route.

    Names are display labels; port_id is the server key. No reverse routes
    are inferred. If a scenario is supplied, options match that scenario.
    """
    if scenario is not None and scenario not in SCENARIOS:
        raise LogisticsError("INVALID_INPUT", "Unknown scenario")
    filter_sql = " AND r.scenario=?" if scenario is not None else ""
    params = (scenario,) if scenario is not None else ()
    try:
        with closing(connect(db_path)) as db:
            return [dict(row) for row in db.execute(
                """SELECT p.port_id, p.port_name, p.region_id, g.region_name,
                          p.comtrade_country_code,
                          COUNT(DISTINCT r.dest_port_id) AS destination_count
                   FROM logistics_ports p
                   JOIN logistics_regions g ON p.region_id=g.region_id
                   JOIN logistics_routes r ON r.origin_port_id=p.port_id
                   WHERE 1=1""" + filter_sql + """
                   GROUP BY p.port_id, p.port_name, p.region_id, g.region_name,
                            p.comtrade_country_code
                   ORDER BY p.port_name, p.port_id""", params
            )]
    except (sqlite3.Error, OSError) as exc:
        raise LogisticsError("DATA_UNAVAILABLE", "Logistics database unavailable") from exc


def list_destinations(
    origin_port_id: str,
    scenario: str | None = None,
    *,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Unique destinations for an origin; include only built scenario options.

    Unknown port is a domain error. A known arrival-only port returns an empty
    list, not fabricated outbound routes.
    """
    origin = _identifier(origin_port_id, "origin_port_id")
    if scenario is not None and scenario not in SCENARIOS:
        raise LogisticsError("INVALID_INPUT", "Unknown scenario")
    filter_sql = " AND r.scenario=?" if scenario is not None else ""
    params = (origin, scenario) if scenario is not None else (origin,)
    try:
        with closing(connect(db_path)) as db:
            if not db.execute("SELECT 1 FROM logistics_ports WHERE port_id=?", (origin,)).fetchone():
                raise LogisticsError("UNKNOWN_PORT", f"Unknown port_id: {origin}")
            result: dict[str, dict[str, Any]] = {}
            rows = db.execute(
                """SELECT d.port_id, d.port_name, d.region_id, g.region_name,
                          d.comtrade_country_code, r.route_id, r.scenario,
                          r.distance_nm, r.distance_km, r.evidence, r.port_status
                   FROM logistics_routes r
                   JOIN logistics_ports d ON d.port_id=r.dest_port_id
                   JOIN logistics_regions g ON g.region_id=d.region_id
                   WHERE r.origin_port_id=?""" + filter_sql + """
                   ORDER BY d.port_name, d.port_id,
                            CASE r.scenario WHEN 'normal' THEN 0 ELSE 1 END""", params
            )
            for row in rows:
                pid = row["port_id"]
                if pid not in result:
                    result[pid] = {
                        k: row[k] for k in (
                            "port_id", "port_name", "region_id", "region_name",
                            "comtrade_country_code"
                        )
                    }
                    result[pid]["scenarios"] = []
                    result[pid]["route_options"] = []
                result[pid]["scenarios"].append(row["scenario"])
                result[pid]["route_options"].append({
                    k: row[k] for k in (
                        "route_id", "scenario", "distance_nm", "distance_km",
                        "evidence", "port_status"
                    )
                })
            return list(result.values())
    except (sqlite3.Error, OSError) as exc:
        raise LogisticsError("DATA_UNAVAILABLE", "Logistics database unavailable") from exc


def calculate_delivery(
    origin_port_id: str,
    dest_port_id: str,
    cargo_t: float,
    scenario: str = "normal",
    departure_date: date | str | None = None,
    extra_cost_usd: float = 0.0,
    snapshot_id: str = DEFAULT_SNAPSHOT,
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Estimate time, full maritime cost and freight per tonne for one voyage.

    cargo_t is tonnes of bulk urea, not DWT.
    departure_date is informational: rates are selected by snapshot_id only.
    All calculations use unrounded values, then round display outputs.
    Raises LogisticsError for unsupported inputs and missing source data.
    """
    origin = _identifier(origin_port_id, "origin_port_id")
    dest = _identifier(dest_port_id, "dest_port_id")
    snapshot_id = _identifier(snapshot_id, "snapshot_id", uppercase=False)
    cargo = _positive_number(cargo_t, "cargo_t")
    extra = _positive_number(extra_cost_usd, "extra_cost_usd", allow_zero=True)
    depart = _departure(departure_date)
    if origin == dest:
        raise LogisticsError("INVALID_INPUT", "Origin and destination must differ")
    if scenario not in SCENARIOS:
        raise LogisticsError("INVALID_INPUT", "scenario must be normal or no_red_sea")
    try:
        with closing(connect(db_path)) as db:
            db.execute("BEGIN")  # One consistent snapshot of all source tables.
            for code in (origin, dest):
                if not db.execute("SELECT 1 FROM logistics_ports WHERE port_id=?", (code,)).fetchone():
                    raise LogisticsError("UNKNOWN_PORT", f"Unknown port_id: {code}")
            route = db.execute(
                _route_query() + " WHERE r.origin_port_id=? AND r.dest_port_id=? AND r.scenario=?",
                (origin, dest, scenario),
            ).fetchone()
            if route is None:
                raise LogisticsError("ROUTE_NOT_FOUND", f"No precomputed route {origin} -> {dest} ({scenario}); choose an available destination and scenario from /logistics/destinations")
            snap = db.execute(
                "SELECT * FROM logistics_snapshots WHERE snapshot_id=?", (snapshot_id,)
            ).fetchone()
            if snap is None:
                raise LogisticsError("SNAPSHOT_NOT_FOUND", f"Unknown snapshot: {snapshot_id}")
            s = _settings(db, snapshot_id)

            # Use minimum suitable class, not cheapest; same choice as workbook.
            vessels = db.execute("SELECT * FROM logistics_vessels").fetchall()
            if not vessels:
                raise LogisticsError("DATA_UNAVAILABLE", "No vessel classes")
            capacities = sorted(
                [(min(v["dwt_t"] * (1-s["dwt_reserve"]), v["grain_m3"]/s["stowage_m3_t"]), v) for v in vessels],
                key=lambda pair: pair[0],
            )
            maximum = capacities[-1][0]
            if not s["min_cargo_t"] <= cargo <= maximum:
                raise LogisticsError(
                    "UNSUPPORTED_CARGO",
                    f"Single full-ship model supports {s['min_cargo_t']:g}–{maximum:.2f} t; other lots need a separate model",
                )
            capacity, vessel = next((p for p in capacities if p[0] >= cargo))
            hire = _require(db.execute(
                "SELECT * FROM logistics_hire_rates WHERE snapshot_id=? AND vessel_class=?",
                (snapshot_id, vessel["vessel_class"]),
            ).fetchone(), "hire rate")
            load_port, unload_port = (
                _require(db.execute(
                    "SELECT * FROM logistics_port_rates WHERE snapshot_id=? AND port_id=?",
                    (snapshot_id, port),
                ).fetchone(), f"port rate {port}")
                for port in (origin, dest)
            )
            fuel = _require(db.execute(
                "SELECT * FROM logistics_fuel_rates WHERE snapshot_id=? AND hub_id=?",
                (snapshot_id, route["bunker_hub"]),
            ).fetchone(), "fuel rate")
            markets = db.execute(
                """SELECT * FROM logistics_benchmarks WHERE origin_region_id=? AND dest_region_id=?
                   ORDER BY quote_date DESC, ABS(parcel_t-?), parcel_t, load_market, dest_market""",
                (route["origin_region_id"], route["dest_region_id"], cargo),
            ).fetchall()

            # Time (days). The repositioning leg is paid for but excluded from delivery time.
            load_days = cargo / load_port["load_tpd"]
            unload_days = cargo / unload_port["discharge_tpd"]
            pure_sea = route["distance_nm"] / (24*vessel["laden_kn"])
            sea = pure_sea * (1+s["weather_ratio"])
            ballast = route["distance_nm"] * s["ballast_ratio"] / (24*vessel["ballast_kn"]) * (1+s["weather_ratio"])
            wait = load_port["wait_days"] + unload_port["wait_days"]
            passage = route["suez_01"]*s["suez_days"] + route["straits_01"]*s["straits_days"]
            port_days = load_days + unload_days + wait + passage
            delivery = sea + port_days
            charter_days = delivery + ballast

            # Costs (USD). Canal charges are reserves, not official tariffs.
            hire_usd = charter_days * hire["hire_usd_day"]
            vlsfo_usd = (sea*vessel["fo_laden_tpd"] + ballast*vessel["fo_ballast_tpd"]) * fuel["vlsfo_usd_t"]
            mgo_usd = ((sea+ballast)*vessel["mgo_sea_tpd"] + port_days*vessel["mgo_port_tpd"]) * fuel["mgo_usd_t"]
            pda = load_port["pda_usd_call"] + unload_port["pda_usd_call"]
            canal = route["suez_01"]*hire["suez_usd_transit"] + route["straits_01"]*s["straits_usd"]
            other = s["misc_usd"] + extra
            direct = hire_usd + vlsfo_usd + mgo_usd + pda + canal + other
            freight = direct / (1-s["margin_ratio"])
            handling = cargo*(load_port["load_usd_t"] + unload_port["discharge_usd_t"])
            total = freight + handling
            per_t = total / cargo
            if not all(math.isfinite(x) for x in (delivery, charter_days, total, per_t)):
                raise LogisticsError("INVALID_INPUT", "Calculation overflow")

            benchmark = None
            if markets:
                m = markets[0]
                close_mass = abs(cargo-m["parcel_t"]) <= m["parcel_t"]*s["benchmark_mass_tolerance"]
                benchmark = {
                    "load_market": m["load_market"], "dest_market": m["dest_market"],
                    "parcel_t": m["parcel_t"], "low_usd_t": m["low_usd_t"],
                    "high_usd_t": m["high_usd_t"], "quote_date": m["quote_date"],
                    "source": m["source"], "scope": m["scope"],
                    "similar_parcel": close_mass, "standard_scenario": scenario == "normal",
                }

            warnings = [
                "Historical pricing snapshot; not a current freight quote.",
                "Departure date does not refresh rates. Select/update the pricing snapshot.",
                "Port charges, loading rates, passage costs and waiting times are assumptions; actual terminal and draft not verified.",
                "No inland logistics, cargo price, duties, storage, or separate cargo insurance unless entered as an extra cost.",
                "Ballast is a positioning cost proxy; not included in delivery duration. Canal reserves cover laden passage only.",
                "Cost sensitivity is a scenario range, not a statistical confidence interval.",
            ]
            if route["evidence"] == "candidate":
                warnings.append("Candidate corridor: seaborne trade volume not confirmed.")
            if benchmark:
                warnings.append("Benchmark is a historical regional market quote, not an actual port-pair quote or a price input.")
            return {
                "route_id": route["route_id"],
                "origin_port_id": origin, "dest_port_id": dest,
                "origin_port_name": route["origin_port_name"], "dest_port_name": route["dest_port_name"],
                "origin_region_id": route["origin_region_id"], "dest_region_id": route["dest_region_id"],
                "scenario": scenario, "distance_nm": route["distance_nm"], "distance_km": route["distance_km"],
                "passages": route["passages"].split(";") if route["passages"] else [],
                "trade_evidence": route["evidence"], "port_status": route["port_status"],
                "cargo_t": cargo, "vessel_class": vessel["vessel_class"], "vessel_payload_t": round(capacity,2),
                "delivery_days": round(delivery,3), "charter_days": round(charter_days,3),
                "total_cost_usd": round(total,2), "cost_usd_per_t": round(per_t,2),
                "freight_usd_per_t": round(freight/cargo,2),
                "low_cost_usd_per_t": round(per_t*(1-s["uncertainty_ratio"]),2),
                "high_cost_usd_per_t": round(per_t*(1+s["uncertainty_ratio"]),2),
                "time_breakdown": {
                    "pure_sea_days": round(pure_sea,3), "sea_with_weather_days": round(sea,3),
                    "loading_days": round(load_days,3), "unloading_days": round(unload_days,3),
                    "waiting_days": round(wait,3), "passage_days": round(passage,3),
                    "ballast_days": round(ballast,3),
                },
                "cost_breakdown_usd": {
                    "hire": round(hire_usd,2), "vlsfo": round(vlsfo_usd,2), "mgo": round(mgo_usd,2),
                    "port_dues": round(pda,2), "canals": round(canal,2), "other_and_extra": round(other,2),
                    "margin_reserve": round(freight-direct,2), "freight": round(freight,2),
                    "cargo_handling": round(handling,2),
                },
                "pricing": {
                    "snapshot_id": snapshot_id, "pricing_mode": snap["pricing_mode"],
                    "description": snap["description"], "requested_departure_date": depart,
                    "hire_period_start": snap["hire_period_start"], "hire_period_end": snap["hire_period_end"],
                    "bunker_hub": fuel["hub_id"], "fuel_price_date": fuel["price_date"],
                    "hire_usd_day": hire["hire_usd_day"], "vlsfo_usd_t": fuel["vlsfo_usd_t"], "mgo_usd_t": fuel["mgo_usd_t"],
                    "currency": "USD",
                },
                "sources": {
                    "distance": route["distance_source"],
                    "vessel": vessel["technical_source"], "hire": hire["source"], "fuel": fuel["source"],
                    "origin_port_rates": load_port["source"], "dest_port_rates": unload_port["source"],
                },
                "benchmark": benchmark,
                "warnings": warnings,
            }
    except (sqlite3.Error, OSError) as exc:
        raise LogisticsError("DATA_UNAVAILABLE", "Logistics database unavailable or incomplete") from exc
