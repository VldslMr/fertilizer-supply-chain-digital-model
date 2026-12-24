"""Общие настройки автоматических проверок."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["JWT_SECRET"] = "test_secret_not_for_production_32_bytes_minimum"
os.environ["JWT_EXPIRE_MINUTES"] = "60"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin123"

from app.main import app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def sample_request() -> dict:
    return json.loads((ROOT / "scripts" / "example_twin_request.json").read_text(encoding="utf-8"))


@pytest.fixture
def auth_headers(client) -> dict[str, str]:
    response = client.post("/auth/token", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
