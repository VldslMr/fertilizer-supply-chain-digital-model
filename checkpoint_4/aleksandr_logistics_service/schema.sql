-- Proposed relational contract for the team's unified DB; SQLite-compatible.
-- Dates are ISO YYYY-MM-01, currency is USD, quantity metric tonnes.
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS logistics_route (
  route_id TEXT PRIMARY KEY,
  origin_country TEXT NOT NULL, dest_country TEXT NOT NULL,
  origin_port TEXT NOT NULL, dest_port TEXT NOT NULL,
  UNIQUE(origin_port,dest_port)
);
CREATE TABLE IF NOT EXISTS logistics_route_variant (
  route_id TEXT NOT NULL REFERENCES logistics_route(route_id),
  scenario TEXT NOT NULL CHECK(scenario IN ('normal','no_red_sea')),
  distance_nm REAL NOT NULL CHECK(distance_nm>0),
  via_hormuz INTEGER NOT NULL CHECK(via_hormuz IN (0,1)),
  via_suez INTEGER NOT NULL CHECK(via_suez IN (0,1)),
  via_bab_el_mandeb INTEGER NOT NULL CHECK(via_bab_el_mandeb IN (0,1)),
  PRIMARY KEY(route_id,scenario)
);
CREATE TABLE IF NOT EXISTS regional_cif_observation (
  route_id TEXT NOT NULL REFERENCES logistics_route(route_id),
  observation_month TEXT NOT NULL,
  tonnes REAL, cif_usd_t REAL, eligible_ml INTEGER NOT NULL CHECK(eligible_ml IN (0,1)),
  source TEXT NOT NULL,
  PRIMARY KEY(route_id,observation_month)
);
CREATE TABLE IF NOT EXISTS logistics_market_observation (
  observation_month TEXT PRIMARY KEY, bdi REAL NOT NULL, brent_usd_bbl REAL NOT NULL
);
-- A run belongs to one route and scenario, and can link to the team's plant table
-- by plant_id after the shared plant identifier is agreed.
CREATE TABLE IF NOT EXISTS logistics_forecast_run (
  run_id TEXT PRIMARY KEY,
  route_id TEXT NOT NULL, scenario TEXT NOT NULL,
  as_of TEXT NOT NULL, price_basis TEXT NOT NULL CHECK(price_basis IN ('FOB','CIF')),
  price_source TEXT NOT NULL, interval_method TEXT NOT NULL,
  plant_id TEXT, market_month TEXT REFERENCES logistics_market_observation(observation_month),
  bdi_used REAL NOT NULL, brent_used REAL NOT NULL,
  inland_usd_t REAL, variable_production_usd_t REAL,
  FOREIGN KEY(route_id,scenario) REFERENCES logistics_route_variant(route_id,scenario)
);
CREATE TABLE IF NOT EXISTS logistics_quote (
  run_id TEXT PRIMARY KEY REFERENCES logistics_forecast_run(run_id),
  status TEXT NOT NULL CHECK(status IN ('estimated','blocked')),
  delivery_usd_t REAL, sea_days_one_way REAL, round_trip_days REAL,
  quote_json TEXT NOT NULL,
  CHECK((status='blocked' AND delivery_usd_t IS NULL) OR
        (status='estimated' AND delivery_usd_t IS NOT NULL AND delivery_usd_t>=0))
);
CREATE TABLE IF NOT EXISTS logistics_price_forecast (
  run_id TEXT NOT NULL REFERENCES logistics_forecast_run(run_id),
  horizon INTEGER NOT NULL CHECK(horizon BETWEEN 1 AND 3),
  target_month TEXT NOT NULL,
  p10 REAL NOT NULL, p50 REAL NOT NULL, p90 REAL NOT NULL,
  point_price REAL,
  CHECK(p10>=0 AND p10<=p50 AND p50<=p90),
  PRIMARY KEY(run_id,horizon)
);
CREATE TABLE IF NOT EXISTS logistics_netback_forecast (
  run_id TEXT NOT NULL REFERENCES logistics_quote(run_id),
  horizon INTEGER NOT NULL,
  applied_delivery_usd_t REAL,
  marine_p10 REAL, marine_p50 REAL, marine_p90 REAL,
  point_marine REAL, plant_p10 REAL, plant_p50 REAL, plant_p90 REAL,
  margin_p10 REAL, margin_p50 REAL, margin_p90 REAL,
  point_plant REAL, point_margin REAL,
  PRIMARY KEY(run_id,horizon),
  FOREIGN KEY(run_id,horizon) REFERENCES logistics_price_forecast(run_id,horizon)
);
