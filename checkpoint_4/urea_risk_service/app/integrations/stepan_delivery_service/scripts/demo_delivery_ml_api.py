"""Demo integration: uvicorn scripts.demo_delivery_ml_api:app --reload"""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"baseline/urea_logistics_module")]
from fastapi import FastAPI
from logistics.api import router as baseline_router
from urea_ml.api import router as ml_router
app=FastAPI(title="Urea logistics calculator")
app.include_router(baseline_router)
app.include_router(ml_router)
