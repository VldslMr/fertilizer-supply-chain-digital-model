PRAGMA foreign_keys = ON;

-- Prefix tables to allow integration into a larger database.
CREATE TABLE logistics_regions (
    region_id TEXT PRIMARY KEY,
    region_name TEXT NOT NULL
);
CREATE TABLE logistics_fuel_hubs (hub_id TEXT PRIMARY KEY);
CREATE TABLE logistics_ports (
    port_id TEXT PRIMARY KEY,
    port_name TEXT NOT NULL,
    region_id TEXT NOT NULL REFERENCES logistics_regions(region_id),
    bunker_hub TEXT NOT NULL REFERENCES logistics_fuel_hubs(hub_id),
    -- Original UN Comtrade country code from corridor source; not ISO/M49.
    comtrade_country_code TEXT NOT NULL
);
CREATE TABLE logistics_routes (
    route_id TEXT PRIMARY KEY,
    origin_port_id TEXT NOT NULL REFERENCES logistics_ports(port_id),
    dest_port_id TEXT NOT NULL REFERENCES logistics_ports(port_id),
    scenario TEXT NOT NULL CHECK(scenario IN ('normal','no_red_sea')),
    distance_nm REAL NOT NULL CHECK(distance_nm > 0),
    distance_km REAL NOT NULL CHECK(distance_km > 0),
    suez_01 INTEGER NOT NULL CHECK(suez_01 IN (0,1)),
    straits_01 INTEGER NOT NULL CHECK(straits_01 IN (0,1)),
    evidence TEXT NOT NULL CHECK(evidence IN ('priority','variant','candidate')),
    port_status TEXT NOT NULL,
    rank INTEGER CHECK(rank > 0),
    passages TEXT NOT NULL,
    distance_source TEXT NOT NULL,
    CHECK(origin_port_id <> dest_port_id),
    UNIQUE(origin_port_id, dest_port_id, scenario)
);
CREATE TABLE logistics_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    hire_period_start TEXT NOT NULL,
    hire_period_end TEXT NOT NULL,
    pricing_mode TEXT NOT NULL,
    CHECK(hire_period_start <= hire_period_end)
);
CREATE TABLE logistics_port_rates (
    snapshot_id TEXT NOT NULL REFERENCES logistics_snapshots(snapshot_id),
    port_id TEXT NOT NULL REFERENCES logistics_ports(port_id),
    load_tpd REAL NOT NULL CHECK(load_tpd > 0),
    discharge_tpd REAL NOT NULL CHECK(discharge_tpd > 0),
    wait_days REAL NOT NULL CHECK(wait_days >= 0),
    pda_usd_call REAL NOT NULL CHECK(pda_usd_call >= 0),
    load_usd_t REAL NOT NULL CHECK(load_usd_t >= 0),
    discharge_usd_t REAL NOT NULL CHECK(discharge_usd_t >= 0),
    data_status TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, port_id)
);
CREATE TABLE logistics_vessels (
    vessel_class TEXT PRIMARY KEY,
    dwt_t REAL NOT NULL CHECK(dwt_t > 0),
    grain_m3 REAL NOT NULL CHECK(grain_m3 > 0),
    laden_kn REAL NOT NULL CHECK(laden_kn > 0),
    ballast_kn REAL NOT NULL CHECK(ballast_kn > 0),
    fo_laden_tpd REAL NOT NULL CHECK(fo_laden_tpd >= 0),
    fo_ballast_tpd REAL NOT NULL CHECK(fo_ballast_tpd >= 0),
    mgo_sea_tpd REAL NOT NULL CHECK(mgo_sea_tpd >= 0),
    mgo_port_tpd REAL NOT NULL CHECK(mgo_port_tpd >= 0),
    technical_source TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE logistics_hire_rates (
    snapshot_id TEXT NOT NULL REFERENCES logistics_snapshots(snapshot_id),
    vessel_class TEXT NOT NULL REFERENCES logistics_vessels(vessel_class),
    hire_usd_day REAL NOT NULL CHECK(hire_usd_day > 0),
    suez_usd_transit REAL NOT NULL CHECK(suez_usd_transit >= 0),
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, vessel_class)
);
CREATE TABLE logistics_fuel_rates (
    snapshot_id TEXT NOT NULL REFERENCES logistics_snapshots(snapshot_id),
    hub_id TEXT NOT NULL REFERENCES logistics_fuel_hubs(hub_id),
    vlsfo_usd_t REAL NOT NULL CHECK(vlsfo_usd_t > 0),
    mgo_usd_t REAL NOT NULL CHECK(mgo_usd_t > 0),
    price_date TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, hub_id)
);
CREATE TABLE logistics_benchmarks (
    origin_region_id TEXT NOT NULL REFERENCES logistics_regions(region_id),
    dest_region_id TEXT NOT NULL REFERENCES logistics_regions(region_id),
    load_market TEXT NOT NULL,
    dest_market TEXT NOT NULL,
    parcel_t REAL NOT NULL CHECK(parcel_t > 0),
    low_usd_t REAL NOT NULL CHECK(low_usd_t >= 0),
    high_usd_t REAL NOT NULL CHECK(high_usd_t >= low_usd_t),
    quote_date TEXT NOT NULL,
    source TEXT NOT NULL,
    scope TEXT NOT NULL,
    PRIMARY KEY (origin_region_id, dest_region_id, load_market, dest_market, parcel_t, quote_date)
);
CREATE TABLE logistics_settings (
    snapshot_id TEXT NOT NULL REFERENCES logistics_snapshots(snapshot_id),
    parameter TEXT NOT NULL,
    value REAL NOT NULL CHECK(value >= 0),
    unit TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, parameter)
);
CREATE TABLE logistics_sources (
    source_id TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    url TEXT NOT NULL
);
CREATE INDEX logistics_ports_region_idx ON logistics_ports(region_id);
CREATE INDEX logistics_ports_country_idx ON logistics_ports(comtrade_country_code);
CREATE INDEX logistics_routes_dest_idx ON logistics_routes(dest_port_id);
