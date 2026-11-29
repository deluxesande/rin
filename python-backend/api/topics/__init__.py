from fastapi import APIRouter

from api.topics import get

PREFIX = "/topics"
router = APIRouter()
router.include_router(get.router, prefix=PREFIX)
