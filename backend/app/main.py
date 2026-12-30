from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.analysis import analysis_router
from app.catalog import catalog_router
from app.config import Settings, settings
from app.one_rm import one_rm_router
from app.security import enforce_rate_limit
from app.videos import video_router
from app.workouts import workout_router


def create_app(app_settings: Settings = settings) -> FastAPI:
    """Build an API application with the supplied settings."""
    application = FastAPI(
        title=app_settings.app_name,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(enforce_rate_limit)],
    )
    application.include_router(catalog_router)
    application.include_router(workout_router)
    application.include_router(analysis_router)
    application.include_router(video_router)
    application.include_router(one_rm_router)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    return application


app = create_app()
