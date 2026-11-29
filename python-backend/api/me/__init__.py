from fastapi import APIRouter

from api.me import get

PREFIX = "/me"
router = APIRouter()
router.include_router(get.router, prefix=PREFIX)
