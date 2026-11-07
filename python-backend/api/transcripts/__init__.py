from fastapi import APIRouter

from api.transcripts import add, get

PREFIX = "/transcripts"
router = APIRouter()
router.include_router(add.router, prefix=PREFIX)
router.include_router(get.router, prefix=PREFIX)
