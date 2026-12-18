"""Public HTTP frontdoor for identity-service."""

from fastapi import FastAPI


def create_app() -> FastAPI:
    """Construct and return the FastAPI public frontdoor application."""
    application = FastAPI(
        title="Identity Service",
        version="0.1.0",
        description="Multi-tenant enterprise identity, authentication, federation, and authorization service.",
    )

    @application.get("/healthz", tags=["system"])
    def healthcheck() -> dict[str, str]:
        return {"status": "ok", "service": "identity-service"}

    return application


app = create_app()
