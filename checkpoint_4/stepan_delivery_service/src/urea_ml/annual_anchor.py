"""Cold-route monthly charge proxy with an external annual HS3102 anchor.
Annual observations are not monthly labels and are never duplicated into months.
"""
import numpy as np
import pandas as pd

AVAILABLE_FROM = "2024-06"  # first full month after displayed 22 May 2024 update;
# retrospective export, not an archived release vintage
TARGET = "cost_usd_per_t"
CANDIDATES = ("annual_median", "annual_latest", "annual_median_region",
              "blend_median_25", "blend_median_50", "blend_region_50")


class AnnualAnchor:
    def __init__(self, monthly, annual, routes):
        self.routes = routes.drop_duplicates("route_id").set_index("route_id")
        valid = annual.loc[annual.usable_positive_reference.eq(True)
                           & annual.annual_reference_usd_per_t.gt(0)].sort_values("year")
        if valid.duplicated(["route_id", "year"]).any():
            raise ValueError("Duplicate annual route-year")
        self.refs = valid.groupby("route_id").annual_reference_usd_per_t.agg(
            median="median", latest="last", years="size")
        self.series = {}
        if monthly.duplicated(["reference_route_id", "month"]).any():
            raise ValueError("Duplicate monthly route-month")
        for r, g in monthly.groupby("reference_route_id"):
            m = pd.PeriodIndex(g.month, freq="M").asi8
            v = g[TARGET].to_numpy(float)
            if not np.all(np.isfinite(v) & (v > 0)):
                raise ValueError("Invalid observed rate")
            self.series[r] = (m, v)
        self._cache = {}

    def _snapshot(self, month):
        if month in self._cache:
            return self._cache[month]
        cut = pd.Period(month, freq="M").ordinal-2
        allpast, recent12, recent6 = {}, {}, {}
        for r, (m, v) in self.series.items():
            allpast[r] = v[m <= cut]
            recent12[r] = v[(m <= cut)&(m > cut-12)]
            recent6[r] = v[(m <= cut)&(m > cut-6)]
        self._cache[month] = allpast, recent12, recent6
        return self._cache[month]

    def predict(self, route_id, month, excluded=()):
        """No target-route monthly labels enter prediction, even when testing.
        'excluded' additionally removes routes used as outer test folds.
        """
        month = str(pd.Period(month, freq="M"))
        if route_id not in self.routes.index:
            raise ValueError("Unsupported route")
        if month < AVAILABLE_FROM:
            raise ValueError("Annual reference not treated as available before June 2024")
        if route_id not in self.refs.index:
            return {"status": "no_annual_reference"}
        allpast, recent12, recent6 = self._snapshot(month)
        excluded = set(excluded) | {route_id}
        meta = self.routes.loc[route_id]
        donors = [r for r in self.series if r not in excluded]
        rg = [r for r in donors if
              self.routes.loc[r, "origin_region"] == meta.origin_region and
              self.routes.loc[r, "dest_region"] == meta.dest_region]
        def pool(d, ids, n):
            vals = np.concatenate([d[r] for r in ids]) if ids else np.array([])
            return float(np.median(vals)) if len(vals)>=n else np.nan
        base = next((v for v in [pool(recent12,rg,3),pool(allpast,rg,3),
                                 pool(recent12,donors,1),pool(allpast,donors,1)]
                     if np.isfinite(v)), np.nan)
        eligible = [r for r in donors if r in self.refs.index and len(recent6[r])>=3]
        if len(eligible)<5 or not np.isfinite(base):
            return {"status": "insufficient_recent_donors"}
        med = {r: float(np.median(recent6[r])/self.refs.loc[r,"median"]) for r in eligible}
        latest = [float(np.median(recent6[r])/self.refs.loc[r,"latest"]) for r in eligible]
        # Regional sharing is intentionally coarse, as the target is at country-pair level.
        region = [r for r in eligible if self.routes.loc[r,"dest_region"] == meta.dest_region]
        if len(region)<3:
            region = [r for r in eligible if self.routes.loc[r,"origin_region"] == meta.origin_region]
        if len(region)<3:
            region = eligible
        mid = float(np.median(list(med.values())))
        lfac = float(np.median(latest))
        rfac = float(np.median([med[r] for r in region]))
        ref = self.refs.loc[route_id]
        a = float(ref["median"] * mid)
        b = float(ref["latest"] * lfac)
        c = float(ref["median"] * rfac)
        return {"status":"ok", "baseline":base, "annual_median":a,
                "annual_latest":b, "annual_median_region":c,
                "blend_median_25":0.75*base+0.25*a,
                "blend_median_50":0.5*base+0.5*a,
                "blend_region_50":0.5*base+0.5*c,
                "annual_static_2021_or_latest":float(ref["latest"]),
                "annual_reference_median":float(ref["median"]),
                "annual_reference_years":int(ref["years"]),
                "market_factor":mid, "market_factor_region":rfac,
                "market_factor_latest":lfac, "donor_count":len(eligible),
                "regional_donor_count":len(region),
                "monthly_cutoff":str(pd.Period(month,freq="M")-2)}
