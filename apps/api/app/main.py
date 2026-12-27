from fastapi import FastAPI
from sqlalchemy import text

from app.core.db import engine

app = FastAPI(title="API", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    with engine.connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok", "database": "ok"}
