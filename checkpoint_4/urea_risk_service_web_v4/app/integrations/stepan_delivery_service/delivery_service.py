"""Stable Python entry point from the repository root; no FastAPI required."""
from .src.urea_ml.delivery_service import estimate_delivery
from .baseline.urea_logistics_module.logistics.calculator import (
    calculate_delivery, list_origins, list_destinations, list_routes, list_ports, LogisticsError,
)
