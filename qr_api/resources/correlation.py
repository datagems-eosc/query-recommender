"""
Correlation id of the request (datagems-eosc/query-recommender#9).

The DataGEMS gateway sends its id in `x-tracking-correlation`. The service:
    - reads it at the start of each request (or `X-Correlation-ID`, kept as a fallback
      for older clients), or creates one
    - returns it in both headers and in `correlationId` of the error bodies
    - writes it in every log line, as `[<id>]`
    - sends it on to the User Profiler, in `x-tracking-correlation`
"""
import contextvars
import logging
import uuid

from starlette.datastructures import Headers, MutableHeaders

HEADER = "x-tracking-correlation"       # the platform's header, sent by the gateway
LEGACY_HEADER = "x-correlation-id"      # still accepted from older clients
MAX_LENGTH = 64

_current: contextvars.ContextVar[str | None] = contextvars.ContextVar("correlation_id", default=None)


def from_headers(headers) -> str:
    '''
    The id of an incoming request: x-tracking-correlation, else X-Correlation-ID, else a new one.
    Empty or blank headers count as missing
    '''
    for name in (HEADER, LEGACY_HEADER):
        value = (headers.get(name) or "").strip()[:MAX_LENGTH]
        if value:
            return value
    return str(uuid.uuid4())


def get() -> str | None:
    '''The id of the current request (None outside a request)'''
    return _current.get()


def use(cid: str | None) -> contextvars.Token:
    '''Makes `cid` the current id. Undo with reset(token)'''
    return _current.set(cid)


def reset(token: contextvars.Token) -> None:
    _current.reset(token)


def outgoing_headers(cid: str | None = None) -> dict[str, str]:
    '''Headers that pass the id (by default the current one) on to another DataGEMS service'''
    cid = cid or get()
    return {HEADER: cid} if cid else {}


def response_headers(cid: str) -> dict[str, str]:
    return {HEADER: cid, "X-Correlation-ID": cid}


class CorrelationMiddleware:
    '''
    Sets the id at the start of each HTTP request and adds it to the response headers.
    Plain ASGI middleware (not BaseHTTPMiddleware), so the id is visible to the endpoints
    and to the threadpool they run in.
    '''
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        cid = from_headers(Headers(scope=scope))
        scope.setdefault("state", {})["cid"] = cid   # request.state.cid
        token = _current.set(cid)

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in response_headers(cid).items():
                    headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_id)
        # Not reset when an exception escapes: the 500 handler, which runs outside this
        # middleware, still logs with the request's id
        _current.reset(token)


_installed = False


def install_log_records() -> None:
    '''
    Gives every log record a `cid` attribute (the current id, "-" outside a request),
    so that formats can use %(cid)s. Done in the record factory rather than in a handler
    filter, so it holds for every handler
    '''
    global _installed
    if _installed:
        return
    previous = logging.getLogRecordFactory()

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        record.cid = _current.get() or "-"
        return record

    logging.setLogRecordFactory(factory)
    _installed = True
