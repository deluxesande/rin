from fastapi import APIRouter

from api.jobs import get, update

PREFIX = "/jobs"
router = APIRouter()
router.include_router(get.router, prefix=PREFIX)
router.include_router(update.router, prefix=PREFIX)
