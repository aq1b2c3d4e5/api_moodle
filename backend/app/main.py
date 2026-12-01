import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .db import init_db
from .routers import acciones, cursos, jobs, macros, navegador, salud

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="api_moodle", lifespan=lifespan)
for r in (salud, cursos, macros, acciones, jobs, navegador):
    app.include_router(r.router)
app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
