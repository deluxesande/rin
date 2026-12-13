from fastapi import APIRouter

from api.transcripts import add, delete, get, notes

PREFIX = "/transcripts"
router = APIRouter()
router.include_router(add.router, prefix=PREFIX)
router.include_router(delete.router, prefix=PREFIX)
router.include_router(get.router, prefix=PREFIX)
router.include_router(notes.router, prefix=PREFIX)
