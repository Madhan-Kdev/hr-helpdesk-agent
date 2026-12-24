"""FastAPI application entrypoint."""

from fastapi import Depends, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.schemas.health import RootResponse


def create_application(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    is_production = resolved_settings.APP_ENV.strip().lower() == "production"

    application = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.API_VERSION,
        debug=False if is_production else resolved_settings.DEBUG,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router, prefix=resolved_settings.API_V1_PREFIX)

    @application.get(
        "/",
        response_model=RootResponse,
        status_code=status.HTTP_200_OK,
        tags=["Root"],
        summary="Service welcome and metadata",
    )
    def read_root(app_settings: Settings = Depends(get_settings)) -> RootResponse:
        """Return a welcome message and basic service metadata."""
        root_is_prod = app_settings.APP_ENV.strip().lower() == "production"
        return RootResponse(
            service=app_settings.APP_NAME,
            message="Welcome to the HR/IT Helpdesk Agent API.",
            environment=app_settings.APP_ENV,
            api_version=app_settings.API_VERSION,
            docs_url=None if root_is_prod else "/docs",
        )

    return application


app = create_application()
