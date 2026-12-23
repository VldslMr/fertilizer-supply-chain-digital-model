"""Independent FastAPI router; include alongside the existing /logistics routes."""
from typing import Literal
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,ConfigDict,Field
if __package__ == "urea_ml":
    from logistics.calculator import LogisticsError
else:
    from ...baseline.urea_logistics_module.logistics.calculator import LogisticsError
from .delivery_service import estimate_delivery

router=APIRouter(prefix="/logistics",tags=["logistics-ml"])
class EstimateRequest(BaseModel):
    model_config=ConfigDict(extra="forbid",allow_inf_nan=False)
    origin_port_id:str=Field(min_length=1)
    dest_port_id:str=Field(min_length=1)
    cargo_t:float=Field(gt=0,strict=True)
    scenario:Literal["normal","no_red_sea"]="normal"
    estimate_month:Literal["2026-12"]="2026-12"

@router.post("/estimate-ml")
def estimate(request:EstimateRequest):
    try:
        return estimate_delivery(**request.model_dump())
    except LogisticsError as exc:
        status=404 if exc.code in ("UNKNOWN_PORT","ROUTE_NOT_FOUND") else 422 if exc.code in ("UNSUPPORTED_CARGO","INVALID_INPUT") else 503
        raise HTTPException(status_code=status,detail={"code":exc.code,"message":str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422,detail={"code":"INVALID_ESTIMATE","message":str(exc)}) from exc
