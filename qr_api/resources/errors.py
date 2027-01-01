"""
Common error format of the DataGEMS services (dg-feature-tracking#9).
"""
import logging
from http import HTTPStatus
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import correlation

logger = logging.getLogger(__name__)

SOURCE = "query-recommender"


class ApiError(Exception):
    """
    Error raised by the endpoints and turned into the common format.

    visibility: 
        - "user" if the message can be shown to the end user, 
        - "system" otherwise
    
    log: optional text written to the logs 
    """

    def __init__(self, status_code: int, code: str, message: str, visibility: str = "system",
                 context: Optional[dict] = None, causes: Optional[list] = None,
                 detail: Any = None, log: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.visibility = visibility
        self.context = context or {}
        self.causes = causes or []
        self.detail = detail
        self.log = log


def validation_parts(errors: list[dict]) -> tuple[dict, list[dict]]:
    """
    Pydantic errors 
        -> (context with {field, message}, legacy FastAPI detail {loc, msg, type})
        """
    context = {"errors": [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in errors]}
    legacy = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in errors]
    return context, legacy


def _cid(request: Request) -> str:
    """
    The request's correlation id, set by CorrelationMiddleware (read from the headers if it did not run).
    The same value on every call for the same request
    """
    if not getattr(request.state, "cid", None):
        request.state.cid = correlation.get() or correlation.from_headers(request.headers)
    return request.state.cid


def _respond(request: Request, status_code: int, code: str, message: str, visibility: str = "system",
             context: Optional[dict] = None, causes: Optional[list] = None, detail: Any = None,
             headers: Optional[dict] = None) -> JSONResponse:
    cid = _cid(request)
    body = {
        "source": SOURCE,
        "code": code,
        "visibility": visibility,
        "message": message,
        "context": context or {},
        "correlationId": cid,
        "causes": causes or [],
        "detail": message if detail is None else detail,
    }
    # the headers are also set by the middleware, except for the 500s, which are sent outside it
    return JSONResponse(body, status_code=status_code,
                        headers={**(headers or {}), **correlation.response_headers(cid)})


def _phrase(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "HTTP error"


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        if exc.log:
            logger.warning("%s: %s", exc.code, exc.log)
        return _respond(request, exc.status_code, exc.code, exc.message, exc.visibility,
                        exc.context, exc.causes, exc.detail)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        # Raised by FastAPI/Starlette itself (unknown route, wrong method, ...): generic text
        return _respond(request, exc.status_code, f"HTTP_{exc.status_code}", _phrase(exc.status_code),
                        headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        context, legacy = validation_parts(exc.errors())
        return _respond(request, 422, "VALIDATION_ERROR", "The request is not valid", "user",
                        context=context, detail=legacy)

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        token = correlation.use(_cid(request))   # this handler runs outside the middleware
        logger.exception("Unexpected error on %s %s", request.method, request.url.path)
        correlation.reset(token)
        return _respond(request, 500, "INTERNAL_ERROR", "Internal server error")