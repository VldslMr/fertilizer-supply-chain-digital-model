"""Historical CIF, four forecast months, and honest coverage."""
import pandas as pd
import pytest
from app.integrations.regional_cif_rolling import dated_service as ds
from app.integrations.regional_cif import netback_service as ns
from app.integrations.regional_cif.current_service import forecast_current_netback

def post(client, auth, start, origin="Saudi Arabia", destination="India", **extra):
    return client.post("/logistics/dated-netback", headers=auth, json={
        "start_month":start,"origin":origin,"destination":destination,**extra})

def test_four_months_and_cutoff(client, auth_headers):
    r=post(client,auth_headers,"2026-12")
    assert r.status_code==200,r.text
    rows=r.json()["forecasts"]
    assert [x["target_month"] for x in rows]==["2026-12-01","2027-01-01","2027-02-01","2027-03-01"]
    assert [x["observation_horizon"] for x in rows]==[1,2,3,4]
    assert all(x["source_kind"]=="forecast" and x["source_month"]=="2026-11-01" for x in rows)
    # Compare overlapping horizons with the untouched original November source.
    prev=forecast_current_netback("Saudi Arabia","India",request_month="2026-12")
    for x,y in zip(rows[1:],prev["forecasts"]):
        assert x["point_cif"]==pytest.approx(y["point_cif"])
    assert len(post(client,auth_headers,"2027-03").json()["forecasts"])==1
    assert post(client,auth_headers,"2027-04").status_code==422
    assert post(client,auth_headers,"2015-03").status_code==422
    assert post(client,auth_headers,"2026-13").status_code==422
    assert post(client,{},"2026-12").status_code==401

def test_observed_value_from_customs(client, auth_headers):
    r=post(client,auth_headers,"2023-10",inland_cost_usd_t=10,production_variable_cost_usd_t=100)
    assert r.status_code==200,r.text
    row=r.json()["forecasts"][0]
    source=pd.read_csv(ds.rs.ROOT.parent/"regional_cif/data/cif_refresh/route_cif_posttest.csv")
    row_src=source[(source.origin=="Jubail (SA)")&(source.dest=="Kandla (IN)")&source.date.str.startswith("2023-10")].iloc[0]
    assert row["point_cif"]==pytest.approx(row_src.cifvalue/row_src.netWgt*1000)
    assert row["tonnes"]==pytest.approx(row_src.netWgt/1000)
    assert row["source_kind"]=="actual"
    assert row["point_plant_margin"]==pytest.approx(row["point_cif"]-row["applied_delivery_usd_t"]-110)
    assert row["p10"]==row["p50"]==row["p90"]==row["point_cif"]

def test_missing_estimated_vs_absent(client,auth_headers):
    r=post(client,auth_headers,"2026-11")
    assert r.status_code==200,r.text
    row=r.json()["forecasts"][0]
    assert row["source_kind"]=="historical_estimate"
    assert row["source_month"]<row["target_month"]
    r=post(client,auth_headers,"2015-04")
    assert r.status_code==200,r.text
    row=r.json()["forecasts"][0]
    assert row["source_kind"]=="unavailable" and row["point_cif"] is None
    assert row["marine_netback"] is None and row["applied_delivery_usd_t"] is None

def test_proxy_and_blocking(client,auth_headers):
    r=post(client,auth_headers,"2026-12",origin="Qatar",destination="USA")
    assert r.status_code==200,r.text
    assert all(x["source_kind"]=="fob_proxy" and x["price_basis"]=="FOB" and x["point_cif"] is None and x["applied_delivery_usd_t"]==0 for x in r.json()["forecasts"])
    r=post(client,auth_headers,"2026-12",hormuz_closed=True)
    assert r.status_code==200,r.text
    assert r.json()["quote"]["delivery_days_estimated"] is None
    assert all(x["marine_netback"] is None for x in r.json()["forecasts"])

def test_coverage_for_period(client,auth_headers,sample_request):
    latest=client.get("/logistics/cif-coverage?as_of=2026-11-01&horizon_days=90").json()
    assert len(latest)==19
    assert not any(x["origin_country"]=="Qatar" and x["dest_country"]=="USA" for x in latest)
    old=client.get("/logistics/cif-coverage?as_of=2015-04-01&horizon_days=90").json()
    assert 0<len(old)<len(latest)
    assert client.get("/logistics/cif-coverage?as_of=2027-01-01&horizon_days=90").json()==[]
    assert all(ds.target_price(x["origin"],x["dest"],t)["source_kind"]=="forecast" for x in latest for t in ds.risk_months("2026-11",90))
    sample_request["simulation"]["as_of"]="2023-09-01"
    sample_request["sale"].update(basis="cif",origin_port="Jubail (SA)",destination_port="Kandla (IN)")
    r=client.post("/forward",json=sample_request,headers=auth_headers)
    assert r.status_code==200,r.text
    assert all(x["source_kind"]=="actual" for x in r.json()["regional_cif_forecasts"])

def test_all_26_forecast_routes_and_horizons():
    counts={}
    for route in ns.supported_routes():
        rows=[ds.target_price(route["origin"],route["dest"],t,allow_fob=True) for t in pd.period_range("2026-12","2027-03",freq="M")]
        kinds={r["source_kind"] for r in rows}
        assert len(kinds)==1
        counts[rows[0]["source_kind"]]=counts.get(rows[0]["source_kind"],0)+1
        assert all(0<r["p10"]<=r["p50"]<=r["p90"] for r in rows)
    assert counts=={"forecast":19,"fob_proxy":7}
