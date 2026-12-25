"""Optional FastAPI router; no changes to the team's main app are needed.
Standalone demo: uvicorn api_adapter:app --host 127.0.0.1 --port 8000
"""
from typing import Literal
from fastapi import FastAPI, APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

try:
    from .netback_service import forecast_netback, supported_routes
    from .current_service import forecast_current_netback
except ImportError:
    from netback_service import forecast_netback, supported_routes
    from current_service import forecast_current_netback

class PriceRow(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    as_of: str
    target_month: str
    horizon: StrictInt = Field(ge=1,le=3)
    p10: float = Field(ge=0,strict=True)
    p50: float = Field(ge=0,strict=True)
    p90: float = Field(ge=0,strict=True)

class NetbackRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    origin: str
    destination: str
    as_of: str
    external_prices: list[PriceRow] | None = None
    price_basis: Literal['CIF','FOB'] | None = None
    price_source: str | None = None
    scenario: Literal['normal','no_red_sea'] = 'normal'
    bdi: float | None = Field(default=None,gt=0,strict=True)
    brent_usd_bbl: float | None = Field(default=None,gt=0,strict=True)
    war_gulf_pct: float | None = Field(default=None,ge=0,strict=True)
    war_red_sea_pct: float | None = Field(default=None,ge=0,strict=True)
    extra_wait_days: float = Field(default=0,ge=0,strict=True)
    hormuz_closed: StrictBool = False
    cargo_insurance_usd_t: float | None = Field(default=None,ge=0,strict=True)
    inland_cost_usd_t: float | None = Field(default=None,ge=0,strict=True)
    production_variable_cost_usd_t: float | None = Field(default=None,ge=0,strict=True)

router=APIRouter(prefix='/logistics',tags=['logistics'])

@router.get('/routes')
def routes():
    return supported_routes()

@router.post('/netback')
def netback(request: NetbackRequest):
    try:
        return forecast_netback(**request.model_dump())
    except KeyError as exc:
        # Only known unsupported-route KeyErrors should become client errors.
        if exc.args and str(exc.args[0]).startswith('Unsupported country/port pair:'):
            raise HTTPException(404,detail=str(exc.args[0])) from exc
        raise
    except (ValueError,TypeError) as exc:
        raise HTTPException(422,detail=str(exc)) from exc

class CurrentNetbackRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    origin: str
    destination: str
    request_month: str | None = None
    scenario: Literal['normal','no_red_sea'] = 'normal'
    hormuz_closed: StrictBool = False
    inland_cost_usd_t: float | None = Field(default=None,ge=0,strict=True)
    production_variable_cost_usd_t: float | None = Field(default=None,ge=0,strict=True)

@router.post('/current-netback')
def current_netback(request: CurrentNetbackRequest):
    try:
        return forecast_current_netback(**request.model_dump())
    except KeyError as exc:
        raise HTTPException(404,detail=str(exc)) from exc
    except (ValueError,TypeError) as exc:
        raise HTTPException(422,detail=str(exc)) from exc

app=FastAPI(title='CP4 Logistics / Netback – local demonstration')
app.include_router(router)
