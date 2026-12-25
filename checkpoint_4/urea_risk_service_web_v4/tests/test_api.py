"""Проверки обязательной части и дополнительных возможностей API."""

from __future__ import annotations

import pytest

import json
from datetime import datetime, timedelta, timezone

import jwt


def test_info(client):
    response = client.get("/info")
    assert response.status_code == 200
    body = response.json()
    assert body["main_scenario"] == "POST /forward с режимами FOB и CIF"
    assert set(body["modules"]) == {"Цифровой двойник", "Ценовая модель", "Морская доставка", "Региональная логистика"}


def test_token_contains_user_and_expiration(client):
    response = client.post("/auth/token", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    token = response.json()["access_token"]
    payload = jwt.decode(token, "test_secret_not_for_production_32_bytes_minimum", algorithms=["HS256"])
    assert payload["sub"] == "admin"
    assert payload["exp"] > datetime.now(timezone.utc).timestamp()


def test_forward_fob_and_saved_detail(client, auth_headers, sample_request):
    response = client.post("/forward", json=sample_request, headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sale_basis"] == "fob"
    assert body["freight"] is None
    assert body["expected_lost_tonnes"] > 0
    assert body["base_result"]["expected_loss_usd"] >= 0
    assert body["monthly_margins"][0]["freight_usd_per_t"] == 0
    assert len(body["components"]) == 1
    component = body["components"][0]
    assert component["probability_service_warning_within_horizon"] >= component["probability_service_interval_within_horizon"]
    detail = client.get(f"/history/{body['run_id']}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["base_result"] == body["base_result"]


def test_forward_cif_subtracts_freight_once(client, auth_headers, sample_request):
    sample_request["sale"]["basis"] = "cif"
    sample_request["sale"]["cif_price_usd_per_t"] = 470.0
    response = client.post("/forward", json=sample_request, headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    freight = body["freight"]["total_usd_per_t"]
    margin = body["monthly_margins"][0]
    expected = 470.0 - freight - margin["energy_cost_usd_per_t"]
    assert margin["margin_usd_per_t"] == round(expected, 2)
    assert margin["freight_usd_per_t"] == round(freight, 2)


def test_reproducibility(client, auth_headers, sample_request):
    first = client.post("/forward", json=sample_request, headers=auth_headers).json()
    second = client.post("/forward", json=sample_request, headers=auth_headers).json()
    assert first["base_result"] == second["base_result"]
    assert first["expected_lost_tonnes"] == second["expected_lost_tonnes"]


def test_validation_errors(client, auth_headers, sample_request):
    sample_request["simulation"]["n_simulations"] = 0
    response = client.post("/forward", json=sample_request, headers=auth_headers)
    assert response.status_code == 422
    sample_request["simulation"]["n_simulations"] = 100
    sample_request["sale"]["basis"] = "cif"
    # No forecast CIF for Qatar → USA in the November snapshot.
    sample_request["sale"]["destination_port"] = "New Orleans (US)"
    sample_request["simulation"]["as_of"] = "2026-11-01"
    response = client.post("/forward", json=sample_request, headers=auth_headers)
    assert response.status_code == 422
    sample_request["simulation"]["as_of"] = "2026-09-01"
    sample_request["sale"]["destination_port"] = "Kandla (IN)"
    sample_request["sale"]["basis"] = "fob"
    sample_request["components"][0]["warning_threshold_hours"] = 9000
    response = client.post("/forward", json=sample_request, headers=auth_headers)
    assert response.status_code == 422


def test_missing_and_expired_token(client, sample_request, auth_headers):
    assert client.post("/forward", json=sample_request).status_code == 401
    invalid = client.post(
        "/forward",
        json=sample_request,
        headers={"Authorization": "Bearer invalid.token.value"},
    )
    assert invalid.status_code == 401
    expired = jwt.encode(
        {"sub": "admin", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        "test_secret_not_for_production_32_bytes_minimum",
        algorithm="HS256",
    )
    response = client.post(
        "/forward",
        json=sample_request,
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert response.status_code == 401


def test_history_pagination_filter_and_validation(client, auth_headers, sample_request):
    for _ in range(3):
        assert client.post("/forward", json=sample_request, headers=auth_headers).status_code == 200
    first = client.get("/history?limit=2&offset=0", headers=auth_headers).json()
    second = client.get("/history?limit=2&offset=2", headers=auth_headers).json()
    ids = [item["id"] for item in first["items"] + second["items"]]
    assert len(first["items"]) == 2
    assert len(second["items"]) == 1
    assert len(ids) == len(set(ids)) == 3
    empty = client.get("/history?region=china", headers=auth_headers).json()
    assert empty["items"] == [] and empty["total"] == 0
    assert client.get("/history?limit=0", headers=auth_headers).status_code == 422
    assert client.get("/history?offset=-1", headers=auth_headers).status_code == 422


def test_protected_delete_preserves_data_on_401(client, auth_headers, sample_request):
    created = client.post("/forward", json=sample_request, headers=auth_headers).json()
    run_id = created["run_id"]
    assert client.delete(f"/history/{run_id}").status_code == 401
    assert client.get(f"/history/{run_id}", headers=auth_headers).status_code == 200
    deleted = client.delete(f"/history/{run_id}", headers=auth_headers)
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get(f"/history/{run_id}", headers=auth_headers).status_code == 404


def test_market_endpoints(client):
    prices = client.get("/market/prices?series=urea&date_from=2026-09-01&date_to=2026-09-01")
    assert prices.status_code == 200 and len(prices.json()) == 1
    gas = client.get("/market/gas?region=middle_east&as_of=2026-09-01")
    assert gas.status_code == 200 and gas.json()["usd_per_mmbtu"] == 2.15
    forecast = client.get("/market/forecast?as_of=2026-09-01")
    assert forecast.status_code == 200 and len(forecast.json()) == 3
    assert [row["p50"] for row in forecast.json()] == [449.5, 464.1, 441.6]
    assert client.get("/market/prices?series=unknown").status_code == 404


def test_insufficient_rights_return_403(client, sample_request):
    from app.security import create_access_token

    token, _ = create_access_token("another_user")
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post("/forward", json=sample_request, headers=headers)
    assert created.status_code == 200
    response = client.delete(f"/history/{created.json()['run_id']}", headers=headers)
    assert response.status_code == 403


def test_openapi_contains_pydantic_schemas(client):
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert "RiskRequest" in schema["components"]["schemas"]
    assert "RiskResponse" in schema["components"]["schemas"]
    assert "NetbackRequest" in schema["components"]["schemas"]
    assert "NetbackResponse" in schema["components"]["schemas"]
    assert "TwinSimulationRequest" in schema["components"]["schemas"]
    assert "TwinSimulationResponse" in schema["components"]["schemas"]
    assert "FreightQuoteRequest" in schema["components"]["schemas"]
    assert "FreightQuoteResponse" in schema["components"]["schemas"]
    assert "/forward" in schema["paths"]
    assert "/logistics/netback" in schema["paths"]
    assert "/twin/simulate" in schema["paths"]
    assert "/freight/quote" in schema["paths"]


def test_logistics_routes_and_internal_netback(client, auth_headers):
    routes = client.get("/logistics/routes")
    assert routes.status_code == 200
    assert len(routes.json()) == 26
    payload = {
        "origin": "Saudi Arabia",
        "destination": "India",
        "as_of": "2023-09",
        "war_gulf_pct": 0.1,
        "cargo_insurance_usd_t": 1.0,
        "inland_cost_usd_t": 10.0,
        "production_variable_cost_usd_t": 100.0,
    }
    response = client.post("/logistics/netback", json=payload, headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["forecasts"]) == 3
    first = body["forecasts"][0]
    delivery = body["quote"]["delivery_usd_t"]
    assert first["applied_delivery_usd_t"] == delivery
    assert first["marine_netback"]["p50"] == first["p50"] - delivery
    assert first["point_plant_margin"] == first["point_cif"] - delivery - 10.0 - 100.0
    blocked = client.post(
        "/logistics/netback",
        json={**payload, "hormuz_closed": True},
        headers=auth_headers,
    )
    assert blocked.status_code == 200
    assert blocked.json()["forecasts"][0]["marine_netback"] is None
    assert client.post("/logistics/netback", json=payload).status_code == 401
    assert client.post(
        "/logistics/netback",
        json={**payload, "origin": "China"},
        headers=auth_headers,
    ).status_code == 404
    assert client.post(
        "/logistics/netback",
        json={**payload, "as_of": "2026-09"},
        headers=auth_headers,
    ).status_code == 422


def test_logistics_external_fob_does_not_subtract_delivery(client, auth_headers):
    prices = [
        {
            "as_of": "2026-09",
            "target_month": month,
            "horizon": horizon,
            "p10": 350.0,
            "p50": 400.0,
            "p90": 450.0,
        }
        for horizon, month in enumerate(["2026-10", "2026-11", "2026-12"], start=1)
    ]
    payload = {
        "origin": "Qatar",
        "destination": "India",
        "as_of": "2026-09",
        "external_prices": prices,
        "price_basis": "FOB",
        "price_source": "Проверочный внешний сценарий",
        "war_gulf_pct": 0.1,
        "cargo_insurance_usd_t": 1.0,
    }
    response = client.post("/logistics/netback", json=payload, headers=auth_headers)
    assert response.status_code == 200, response.text
    first = response.json()["forecasts"][0]
    assert first["applied_delivery_usd_t"] == 0.0
    assert first["marine_netback"]["p50"] == 400.0


def test_forward_uses_regional_cif_when_manual_price_is_absent(client, auth_headers, sample_request):
    sample_request["sale"].update({
        "basis": "cif",
        "origin_port": "Jubail (SA)",
        "destination_port": "Kandla (IN)",
        "war_gulf_pct": 0.1,
    })
    sample_request["simulation"]["as_of"] = "2023-09-01"
    response = client.post("/forward", json=sample_request, headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sale_price_source"] == "Фактический региональный CIF (UN Comtrade)"
    assert body["base_result"]["price_case"] == "point_cif"
    assert len(body["regional_cif_forecasts"]) == 3
    first = body["regional_cif_forecasts"][0]
    assert first["source_kind"] == "actual"
    assert first["point_cif"] == pytest.approx(406.864459128355)
    margin = body["monthly_margins"][0]
    assert margin["sale_price_usd_per_t"] == round(first["point_cif"], 2)
    expected = margin["sale_price_usd_per_t"] - margin["energy_cost_usd_per_t"] - margin["freight_usd_per_t"]
    assert abs(margin["margin_usd_per_t"] - expected) <= 0.02
    assert body["trade_context"]["route_valid_cif_count"] > 0


def test_twin_parameters_and_direct_simulation(client, auth_headers, sample_request):
    parameters = client.get("/twin/parameters")
    assert parameters.status_code == 200
    assert parameters.json()["grid_points"] == 672
    assert len(parameters.json()["failure_models"]) == 3
    payload = {
        "plant": sample_request["plant"],
        "horizon_days": 30,
        "n_simulations": 50,
        "seed": 7,
        "components": sample_request["components"],
    }
    assert client.post("/twin/simulate", json=payload).status_code == 401
    first_response = client.post("/twin/simulate", json=payload, headers=auth_headers)
    second_response = client.post("/twin/simulate", json=payload, headers=auth_headers)
    assert first_response.status_code == 200, first_response.text
    first = first_response.json()
    second = second_response.json()
    assert len(first["daily_availability"]) == 30
    assert first["daily_availability"] == second["daily_availability"]
    assert first["events"] == second["events"]
    assert first["expected_lost_tonnes"] == second["expected_lost_tonnes"]
    assert first["event_count"] == first["events_returned"]
    assert len(first["components"]) == 1
    assert all(0 <= row["mean_availability"] <= 1 for row in first["daily_availability"])
    invalid = json.loads(json.dumps(payload))
    invalid["plant"]["pressure_kpa"] = 180 * 101.325
    assert client.post("/twin/simulate", json=invalid, headers=auth_headers).status_code == 422


def test_freight_reference_and_direct_quote(client, auth_headers):
    reference = client.get("/freight/reference")
    assert reference.status_code == 200
    assert len(reference.json()["routes"]) == 52
    assert len(reference.json()["vessels"]) == 3
    payload = {
        "origin_port": "Mesaieed (QA)",
        "destination_port": "Kandla (IN)",
        "as_of": "2026-09-01",
        "route_scenario": "normal",
        "vessel_class": "Supramax",
        "war_gulf_pct": 0.1,
        "annual_volume_t": 1000000.0,
    }
    assert client.post("/freight/quote", json=payload).status_code == 401
    response = client.post("/freight/quote", json=payload, headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    components = body["hire_usd_per_t"] + body["fuel_usd_per_t"] + body["fees_usd_per_t"] + body["war_usd_per_t"]
    assert abs(body["total_usd_per_t"] - components) < 1e-9
    expected_fleet = 1000000.0 / body["parcel_t"] * body["voyage_days"] / 365.0
    assert abs(body["fleet_vessels_required"] - expected_fleet) < 1e-12
    assert body["via_hormuz"] is True
    assert body["bdi_market_month"] == "2026-09-01"
    assert client.post(
        "/freight/quote",
        json={**payload, "bdi": 1400.0},
        headers=auth_headers,
    ).status_code == 422
    assert client.post(
        "/freight/quote",
        json={**payload, "origin_port": "Unknown"},
        headers=auth_headers,
    ).status_code == 404



def test_nested_responses_use_named_pydantic_schemas(client):
    document = client.get("/openapi.json").json()
    schemas = document["components"]["schemas"]
    expected_refs = {
        "RiskResponse": (
            "freight",
            "trade_context",
            "forecasts",
            "model_versions",
            "regional_cif_forecasts",
        ),
        "TradeContext": (
            "origin_latest_export",
            "destination_latest_import",
            "route_latest_cif",
        ),
        "TwinParametersResponse": (
            "nominal_operating_point",
            "failure_models",
            "response_grid",
            "simulation",
        ),
        "TwinSimulationResponse": ("initial_operating_point",),
        "FreightQuote": ("assumptions",),
        "InfoResponse": ("modules",),
    }
    for model_name, fields in expected_refs.items():
        for field in fields:
            assert "$ref" in json.dumps(schemas[model_name]["properties"][field])
    for model_name in (
        "RouteFreightQuote",
        "PriceForecastResponse",
        "RegionalCifForecast",
        "TradeRecord",
        "RouteCifRecord",
        "ModelVersions",
        "FailureModelParameters",
        "FreightAssumptions",
        "HealthResponse",
        "RootResponse",
    ):
        assert model_name in schemas
    bearer_schemes = [
        scheme for scheme in document["components"]["securitySchemes"].values()
        if scheme.get("type") == "http" and scheme.get("scheme") == "bearer"
    ]
    assert bearer_schemes
    assert document["paths"]["/forward"]["post"]["security"]
    assert document["paths"]["/logistics/estimate-ml"]["post"]["security"]
