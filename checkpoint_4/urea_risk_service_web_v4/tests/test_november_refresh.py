"""Regression tests for the November 2026 market snapshot."""
import pytest

def test_latest_market_snapshot(client):
    r = client.get("/market/prices?series=urea&date_from=2026-11-01")
    assert r.status_code == 200 and r.json()[0]["month"] == "2026-11-01"
    forecast = client.get("/market/forecast")
    assert forecast.status_code == 200, forecast.text
    rows = forecast.json()
    assert [r["target_month"] for r in rows] == ["2026-12-01", "2027-01-01", "2027-02-01"]
    assert rows[0]["p50"] == 399.5

def test_latest_forward_cif(client, auth_headers, sample_request):
    sample_request["simulation"]["as_of"] = "2026-11-01"
    sample_request["sale"]["basis"] = "cif"
    response = client.post("/forward", headers=auth_headers, json=sample_request)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["base_result"]["price_case"] == "point_cif"
    assert result["regional_cif_forecasts"][0]["point_cif"] == pytest.approx(454.6705536114)
    assert result["monthly_margins"][0]["sale_price_usd_per_t"] == 454.67
    assert result["trade_context"]["route_latest_cif"]["month"] > "2023-09-01"

def test_current_netback_cif(client, auth_headers):
    response = client.post("/logistics/current-netback", headers=auth_headers, json={
        "origin":"Saudi Arabia","destination":"Brazil","request_month":"2026-12",
        "inland_cost_usd_t":10,"production_variable_cost_usd_t":100})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["forecast_mode"] == "regional_cif_from_lisa"
    assert result["effective_observation_month"] == "2026-11-01"
    assert result["market"]["bdi_month"] == "2026-09-01"
    assert result["market"]["brent_month"] == "2026-11-01"
    assert result["quote"]["delivery_days_estimated"] > 0
    assert [r["target_month"] for r in result["forecasts"]] == ["2027-01-01", "2027-02-01", "2027-03-01"]
    assert [r["observation_horizon"] for r in result["forecasts"]] == [2,3,4]
    r = result["forecasts"][0]
    assert r["point_marine_netback"] == pytest.approx(r["point_cif"] - result["quote"]["delivery_usd_t"])

def test_current_netback_fob_proxy_and_blocking(client, auth_headers):
    payload = {"origin":"Qatar","destination":"USA","request_month":"2026-12"}
    assert client.post("/logistics/current-netback", json=payload).status_code == 401
    res = client.post("/logistics/current-netback", headers=auth_headers, json=payload)
    assert res.status_code == 200, res.text
    result = res.json()
    assert result["forecast_mode"] == "global_fob_proxy"
    assert all(r["applied_delivery_usd_t"] == 0 for r in result["forecasts"])
    res = client.post("/logistics/current-netback", headers=auth_headers, json={**payload,"hormuz_closed":True})
    assert res.status_code == 200, res.text
    assert res.json()["quote"]["delivery_days_estimated"] is None
    assert res.json()["forecasts"][0]["marine_netback"] is None

def test_november_freight(client, auth_headers):
    r = client.post("/freight/quote", headers=auth_headers, json={
        "origin_port":"Mesaieed (QA)","destination_port":"Kandla (IN)","as_of":"2026-11-01",
        "route_scenario":"normal","vessel_class":"Supramax"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["bdi_market_month"] == "2026-09-01"
    assert b["brent_market_month"] == "2026-11-01"
