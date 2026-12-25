"""Отдельная тестовая база и клиент API."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

TEST_DB = Path(tempfile.gettempdir()) / "urea_risk_service_tests.db"
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["JWT_SECRET"] = "test_secret_not_for_production_32_bytes_minimum"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin123"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db.base import Base
from app.db.models import RiskRun
from app.db.session import SessionLocal, engine
from app.main import app

Base.metadata.create_all(bind=engine)


@pytest.fixture(autouse=True)
def clean_runs():
    with SessionLocal() as db:
        db.execute(delete(RiskRun))
        db.commit()
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(client):
    response = client.post("/auth/token", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def sample_request():
    return {
        "plant": {
            "name": "QAFCO demo",
            "region": "middle_east",
            "technology": "Среднемировой газовый SMR",
            "capacity_t_per_day": 3500,
            "load_factor": 0.9,
            "catalyst_activity": 1.0,
        },
        "sale": {
            "basis": "fob",
            "origin_port": "Mesaieed (QA)",
            "destination_port": "Kandla (IN)",
        },
        "simulation": {
            "as_of": "2026-09-01",
            "horizon_days": 90,
            "n_simulations": 100,
            "seed": 42,
        },
        "components": [
            {
                "component_id": "reformer_catalyst",
                "initial_operating_hours": 7000,
                "service_interval_hours": 8000,
                "warning_threshold_hours": 100,
            }
        ],
    }
