"""
Application entry point.
"""
from fastapi import FastAPI

from app.core.config import settings
from app.core.database import db_lifespan
from app.core.exceptions import register_exception_handlers
from app.api.v1.skills import router as skills_router


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        lifespan=db_lifespan,
    )

    register_exception_handlers(app)

    # Routers
    app.include_router(skills_router, prefix="/api/v1")

    @app.get("/health", tags=["System"])
    async def health_check():
        return {"status": "ok", "version": settings.APP_VERSION}

    return app


app = create_app()
