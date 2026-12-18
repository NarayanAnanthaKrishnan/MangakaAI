import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def generation_mode() -> Literal["mock", "live"]:
    value = os.getenv("MAGE_MOCK_MODE", "true").strip().lower()
    if value == "true":
        return "mock"
    if value != "false":
        raise RuntimeError("MAGE_MOCK_MODE must be true or false.")
    if not os.getenv("MAGE_API_KEY", "").strip():
        raise RuntimeError("Set MAGE_API_KEY to enable live mode.")
    return "live"


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    generation_mode: Literal["mock", "live"]


mode = generation_mode()
app = FastAPI(title="Mangaka AI", docs_url=None, redoc_url=None)


@app.get("/api/health", response_model=Health)
async def health() -> Health:
    return Health(generation_mode=mode)
