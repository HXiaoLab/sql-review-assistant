from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .catalog import databases
from .database import schema_for
from .model import SQLModel
from .service import run_policy

app = FastAPI(title="SQL Review Assistant", version="1.0.0")
STATIC = Path(__file__).with_name("static")


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    database: str = "library"
    policy: Literal["single", "on_error", "always"] = "on_error"
    evidence: str = Field(default="", max_length=1500)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"status": "up"}


@app.get("/databases")
def catalog():
    return {"databases": sorted(databases())}


@app.get("/schema/{database}")
def schema(database: str):
    path = databases().get(database)
    if path is None:
        raise HTTPException(404, "Unknown database")
    return {"database": database, "schema": schema_for(path)}


@app.post("/ask")
def ask(request: Ask):
    path = databases().get(request.database)
    if path is None:
        raise HTTPException(404, "Unknown database")
    if not request.question.strip():
        raise HTTPException(422, "Enter a question.")
    try:
        result = run_policy(path, request.question.strip(), request.evidence,
                            SQLModel(), request.policy)
    except (RuntimeError, OSError) as error:
        raise HTTPException(503, "The language model could not complete the request. Check the model service and try again.") from error
    return {"database": request.database, "policy": request.policy, **result}
