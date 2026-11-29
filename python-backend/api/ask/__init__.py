from fastapi import APIRouter

from api.ask import add

PREFIX = "/ask"
router = APIRouter()
router.include_router(add.router, prefix=PREFIX)
