from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse

import settings
from api import ask, corrections, jobs, me, papers, topics, transcripts, units
from services.ai.gemini import check_config as check_gemini
from services.auth.verify import check_config as check_auth
from services.db.engine import close_db, open_db
from services.storage.s3 import check_config as check_storage


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Refuse to start without storage, AI or auth settings
    check_storage()
    check_gemini()
    if not settings.AUTH_ALLOW_INSECURE_DEV:
        check_auth()
    open_db()
    yield
    close_db()


app = FastAPI(title="Rin", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_error(request: Request, error: HTTPException):
    # One error shape everywhere: {"error": "<human sentence>"}
    return JSONResponse({"error": error.detail}, status_code=error.status_code, headers=error.headers)


app.include_router(me.router)
app.include_router(corrections.router)
app.include_router(units.router)
app.include_router(transcripts.router)
app.include_router(jobs.router)
app.include_router(papers.router)
app.include_router(topics.router)
app.include_router(ask.router)
