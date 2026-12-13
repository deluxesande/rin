from fastapi import APIRouter

from api.corrections import add, delete, get

PREFIX = "/corrections"
router = APIRouter()
router.include_router(add.router, prefix=PREFIX)
router.include_router(get.router, prefix=PREFIX)
router.include_router(delete.router, prefix=PREFIX)
