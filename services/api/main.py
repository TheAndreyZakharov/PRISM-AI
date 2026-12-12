from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="PRISM-AI", docs_url=None, redoc_url=None, openapi_url=None)


class Health(BaseModel):
    status: Literal["ok"] = "ok"


@app.get("/health")
def health() -> Health:
    return Health()
