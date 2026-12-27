from fastapi import Depends, FastAPI
from sqlalchemy import text

from app.api import auth
from app.api.deps import check_csrf
from app.core.db import engine

app = FastAPI(title="API", version="0.1.0")
app.include_router(auth.router, dependencies=[Depends(check_csrf)])


@app.get("/health")
def health() -> dict[str, str]:
    with engine.connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok", "database": "ok"}
