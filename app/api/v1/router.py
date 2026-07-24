from fastapi import APIRouter, Depends

from app.api.dependencies import verify_api_key
from app.api.v1.endpoints import user

api_router = APIRouter(dependencies=[Depends(verify_api_key)])
api_router.include_router(user.router)
