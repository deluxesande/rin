from contextlib import asynccontextmanager

from fastapi import FastAPI

import settings
from api import jobs, lectures, uploads
from services.db.engine import close_db, open_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.UPLOAD_DIR.mkdir(exist_ok=True)
    open_db()
    yield
    close_db()


app = FastAPI(title="Rin", lifespan=lifespan)
app.include_router(lectures.router)
app.include_router(uploads.router)
app.include_router(jobs.router)
