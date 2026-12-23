"""Register router in the shared FastAPI app; app is only a local demo."""
from fastapi import APIRouter, FastAPI
from .baseline.urea_logistics_module.logistics.api import router as physics_router
from .src.urea_ml.api import router as ml_router

router = APIRouter()
router.include_router(physics_router)
router.include_router(ml_router)
app = FastAPI(title="Stepan — marine delivery (CP4)")
app.include_router(router)
