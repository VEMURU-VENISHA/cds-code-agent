"""FastAPI application entrypoint with secret-redacted logging and centralized error handling."""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.config import configure_logging, get_settings

settings = get_settings()
configure_logging([settings.sap_password, settings.gemini_api_key])
logger = logging.getLogger("cds_cube_agent.main")

app = FastAPI(
    title="SAP S/4HANA Intelligent CDS Cube Code Generation Agent",
    version="1.0.0",
    description="Metadata-grounded, rule-validated ABAP CDS Cube generator for SAP S3D ADT.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal server error: {type(exc).__name__}"},
    )


app.include_router(router)
