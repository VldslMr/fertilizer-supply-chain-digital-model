"""Проверки полной интеграции расчета доставки."""

from __future__ import annotations


def test_delivery_catalogues_and_cascading_destinations(client):
    ports = client.get("/logistics/ports")
    routes = client.get("/logistics/delivery-routes")
    normal = client.get("/logistics/delivery-routes?scenario=normal")
    origins = client.get("/logistics/origins?scenario=normal")
    destinations = client.get(
        "/logistics/destinations?origin_port_id=QAMES&scenario=normal"
    )
    assert ports.status_code == 200
    assert routes.status_code == 200
    assert len(ports.json()) == 27
    assert len(routes.json()) == 66
    assert len(normal.json()) == 33
    assert origins.status_code == 200 and origins.json()
    assert destinations.status_code == 200
    assert "BRPNG" in {row["port_id"] for row in destinations.json()}
    assert client.get(
        "/logistics/destinations?origin_port_id=UNKNOWN"
    ).status_code == 404


def test_delivery_estimate_is_protected_and_matches_release(client, auth_headers):
    payload = {
        "origin_port_id": "QAMES",
        "dest_port_id": "BRPNG",
        "cargo_t": 40000,
        "scenario": "normal",
        "estimate_month": "2026-12",
    }
    assert client.post("/logistics/estimate-ml", json=payload).status_code == 401
    response = client.post(
        "/logistics/estimate-ml", json=payload, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["estimated_cost_usd"] == 2484124.52
    assert body["estimated_cost_usd_per_t"] == 62.1
    assert body["delivery_days"] == 45.257
    assert body["statistical_estimate"]["total_usd"] == body["estimated_cost_usd"]
    assert body["physical_estimate"]["total_cost_usd"] != body["estimated_cost_usd"]
    assert body["historical_argus_benchmark"] is None
    assert client.post(
        "/logistics/estimate-ml",
        json={**payload, "dest_port_id": "CNTAO"},
        headers=auth_headers,
    ).status_code == 404
    assert client.post(
        "/logistics/estimate-ml",
        json={**payload, "cargo_t": 9999},
        headers=auth_headers,
    ).status_code == 422
    assert client.post(
        "/logistics/estimate-ml",
        json={**payload, "estimate_month": "2027-01"},
        headers=auth_headers,
    ).status_code == 422


def test_physical_delivery_is_a_separate_alternative(client, auth_headers):
    payload = {
        "origin_port_id": "QAMES",
        "dest_port_id": "BRPNG",
        "cargo_t": 40000,
        "scenario": "normal",
    }
    assert client.post("/logistics/calculate", json=payload).status_code == 401
    response = client.post(
        "/logistics/calculate", json=payload, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    time = body["time_breakdown"]
    expected_days = sum(time[key] for key in (
        "sea_with_weather_days",
        "loading_days",
        "unloading_days",
        "waiting_days",
        "passage_days",
    ))
    assert abs(body["delivery_days"] - expected_days) <= 0.002
    costs = body["cost_breakdown_usd"]
    assert abs(
        body["total_cost_usd"] - costs["freight"] - costs["cargo_handling"]
    ) <= 0.02
    assert body["pricing"]["currency"] == "USD"
    assert body["cost_usd_per_t"] > 0


def test_no_red_sea_uses_only_physical_estimate(client, auth_headers):
    payload = {
        "origin_port_id": "QAMES",
        "dest_port_id": "BRPNG",
        "cargo_t": 40000,
        "scenario": "no_red_sea",
    }
    response = client.post(
        "/logistics/estimate-ml", json=payload, headers=auth_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["statistical_estimate"] is None
    assert body["cost_basis"] == "engineering_historical_rate_snapshot"
    assert body["cost_reference_month"] == "2026-Q1"
    assert body["estimated_cost_usd"] == body["physical_estimate"]["total_cost_usd"]


def test_delivery_openapi_contains_schemas_and_routes(client):
    document = client.get("/openapi.json").json()
    for path in (
        "/logistics/ports",
        "/logistics/delivery-routes",
        "/logistics/origins",
        "/logistics/destinations",
        "/logistics/estimate-ml",
        "/logistics/calculate",
    ):
        assert path in document["paths"]
    assert "DeliveryEstimateRequest" in document["components"]["schemas"]
    assert "DeliveryEstimateResponse" in document["components"]["schemas"]
    assert "DeliveryRequest" in document["components"]["schemas"]
    assert "DeliveryResponse" in document["components"]["schemas"]
