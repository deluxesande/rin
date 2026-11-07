from contextlib import asynccontextmanager

from fastapi import FastAPI

from api import jobs, transcripts, units
from services.db.engine import close_db, open_db
from services.storage.s3 import check_config


@asynccontextmanager
async def lifespan(app: FastAPI):
    check_config()  # refuse to start without storage settings
    open_db()
    yield
    close_db()


app = FastAPI(title="Rin", lifespan=lifespan)
app.include_router(units.router)
app.include_router(transcripts.router)
app.include_router(jobs.router)
