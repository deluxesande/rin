from fastapi import APIRouter

from api.units import add, delete, get

PREFIX = "/units"
router = APIRouter()
router.include_router(add.router, prefix=PREFIX)
router.include_router(get.router, prefix=PREFIX)
router.include_router(delete.router, prefix=PREFIX)
