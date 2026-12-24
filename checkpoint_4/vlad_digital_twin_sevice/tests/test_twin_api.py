"""Проверки HTTP API самостоятельного цифрового двойника."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest

TEST_SECRET = "test_secret_not_for_production_32_bytes_minimum"


def test_root_info_health_and_docs(client) -> None:
    root = client.get("/")
    assert root.status_code == 200
    assert root.json()["docs"] == "/docs"
    info = client.get("/info")
    assert info.status_code == 200
    assert info.json()["main_scenario"] == "POST /twin/simulate"
    assert info.json()["grid_points"] == 672
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "model_version": "twin:0.3.0", "grid_points": 672}
    assert client.get("/docs").status_code == 200


def test_parameters_describe_complete_physical_grid(client) -> None:
    response = client.get("/twin/parameters")
    assert response.status_code == 200
    body = response.json()
    assert body["model_version"] == "twin:0.3.0"
    assert body["time_step_days"] == 1.0
    assert body["grid_points"] == 672
    grid = body["response_grid"]
    assert len(grid["catalyst_activity"]) == 7
    assert len(grid["pressure_atm"]) == 12
    assert len(grid["burner_heat_flux"]) == 8
    assert len(grid["outputs"]) == 9
    assert set(body["failure_models"]) == {"catalyst_aging", "heat_loss", "pressure_drop"}


def test_token_contains_subject_and_expiration(client) -> None:
    response = client.post("/auth/token", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 3600
    payload = jwt.decode(body["access_token"], TEST_SECRET, algorithms=["HS256"])
    assert payload["sub"] == "admin"
    assert payload["exp"] > datetime.now(timezone.utc).timestamp()
    wrong = client.post("/auth/token", json={"username": "admin", "password": "wrong"})
    assert wrong.status_code == 401


def test_simulation_matches_control_result(client, auth_headers, sample_request) -> None:
    response = client.post("/twin/simulate", json=sample_request, headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["model_version"] == "twin:0.3.0"
    assert body["planned_daily_output_t"] == 3150.0
    assert body["expected_downtime_days"] == pytest.approx(2.28143, abs=1e-6)
    assert body["p90_downtime_days"] == pytest.approx(8.125353, abs=1e-6)
    assert body["expected_lost_tonnes"] == pytest.approx(7186.506, abs=1e-3)
    assert body["p90_lost_tonnes"] == pytest.approx(25594.862, abs=1e-3)
    assert body["probability_any_failure"] == 0.529
    assert body["event_count"] == 696
    assert body["events_returned"] == 100
    assert body["events_truncated"] is True
    assert len(body["daily_availability"]) == 90
    assert len(body["components"]) == 1
    component = body["components"][0]
    assert component["expected_remaining_hours"] == 0.0
    assert component["probability_service_interval_within_horizon"] == 1.0
    assert "не прогноз времени до отказа" in component["interpretation"]


def test_simulation_is_reproducible(client, auth_headers, sample_request) -> None:
    sample_request["n_simulations"] = 100
    first = client.post("/twin/simulate", json=sample_request, headers=auth_headers)
    second = client.post("/twin/simulate", json=sample_request, headers=auth_headers)
    assert first.status_code == second.status_code == 200
    first_body = first.json()
    second_body = second.json()
    assert first_body["daily_availability"] == second_body["daily_availability"]
    assert first_body["events"] == second_body["events"]
    assert first_body["expected_lost_tonnes"] == second_body["expected_lost_tonnes"]


def test_missing_invalid_and_expired_tokens_return_401(client, sample_request, auth_headers) -> None:
    assert client.post("/twin/simulate", json=sample_request).status_code == 401
    invalid = client.post(
        "/twin/simulate",
        json=sample_request,
        headers={"Authorization": "Bearer invalid.token.value"},
    )
    assert invalid.status_code == 401
    expired = jwt.encode(
        {"sub": "admin", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        TEST_SECRET,
        algorithm="HS256",
    )
    response = client.post(
        "/twin/simulate",
        json=sample_request,
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert response.status_code == 401
    assert client.post("/twin/simulate", json=sample_request, headers=auth_headers).status_code == 200


def test_request_validation(client, auth_headers, sample_request) -> None:
    sample_request["n_simulations"] = 0
    assert client.post("/twin/simulate", json=sample_request, headers=auth_headers).status_code == 422
    sample_request["n_simulations"] = 10
    sample_request["plant"]["repair_days"] = {"unknown_failure": 2.0}
    assert client.post("/twin/simulate", json=sample_request, headers=auth_headers).status_code == 422
    sample_request["plant"]["repair_days"] = {"heat_loss": 0.0}
    assert client.post("/twin/simulate", json=sample_request, headers=auth_headers).status_code == 422
    sample_request["plant"]["repair_days"] = {}
    sample_request["components"][0]["warning_threshold_hours"] = 9000
    assert client.post("/twin/simulate", json=sample_request, headers=auth_headers).status_code == 422
    sample_request["components"][0]["warning_threshold_hours"] = 100
    sample_request["unexpected"] = True
    assert client.post("/twin/simulate", json=sample_request, headers=auth_headers).status_code == 422


def test_initial_accident_state_returns_422(client, auth_headers, sample_request) -> None:
    sample_request["n_simulations"] = 10
    sample_request["plant"]["pressure_kpa"] = 180 * 101.325
    response = client.post("/twin/simulate", json=sample_request, headers=auth_headers)
    assert response.status_code == 422
    assert "аварийным порогом" in response.json()["detail"]


def test_openapi_contains_only_standalone_schemas_and_routes(client) -> None:
    schema = client.get("/openapi.json").json()
    assert "TwinSimulationRequest" in schema["components"]["schemas"]
    assert "TwinSimulationResponse" in schema["components"]["schemas"]
    assert "PlantInput" in schema["components"]["schemas"]
    assert "ComponentResult" in schema["components"]["schemas"]
    assert set(schema["paths"]) == {
        "/",
        "/info",
        "/health",
        "/auth/token",
        "/twin/parameters",
        "/twin/simulate",
    }
    serialized = str(schema)
    assert "RiskRequest" not in serialized
    assert "Владислав" not in serialized
