"""Standalone demonstration; omit this file when wiring into the team's app."""
from fastapi import FastAPI
from logistics.api import router

app = FastAPI(title="Urea logistics demo", version="1.1")
app.include_router(router)
