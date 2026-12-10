"""RFC 7807 ProblemDetails exception model and handlers."""

from __future__ import annotations

import uuid
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ProblemException(Exception):
    """Domain/HTTP error rendered as RFC 7807 application/problem+json."""

    def __init__(
        self,
        status: int,
        title: str,
        error_code: str,
        detail: str,
        type_uri: str = "https://tripmind.vn/errors",
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.title = title
        self.error_code = error_code
        self.detail = detail
        self.type_uri = f"{type_uri.rstrip('/')}/{error_code.lower()}"


def build_problem_response(
    request: Request,
    status: int,
    title: str,
    error_code: str,
    detail: str,
    type_uri: str | None = None,
) -> JSONResponse:
    """Create a ProblemDetails JSONResponse with trace_id."""
    trace_id = getattr(request.state, "trace_id", None) or str(uuid.uuid4())
    payload = {
        "type": type_uri or f"https://tripmind.vn/errors/{error_code.lower()}",
        "title": title,
        "status": status,
        "error_code": error_code,
        "detail": detail,
        "trace_id": trace_id,
    }
    return JSONResponse(status_code=status, content=payload, media_type="application/problem+json")


def register_exception_handlers(app: FastAPI) -> None:
    """Register global ProblemDetails handlers on FastAPI app."""

    @app.exception_handler(ProblemException)
    async def handle_problem_exception(request: Request, exc: ProblemException) -> JSONResponse:
        return build_problem_response(
            request=request,
            status=exc.status,
            title=exc.title,
            error_code=exc.error_code,
            detail=exc.detail,
            type_uri=exc.type_uri,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return build_problem_response(
            request=request,
            status=400,
            title="Request validation failed",
            error_code="VALIDATION_ERROR",
            detail=str(exc.errors()),
        )
