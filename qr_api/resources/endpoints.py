from typing import Any
from fastapi import APIRouter, Depends, Request
from qr_api.resources.errors import ApiError, _cid
from qr_api.resources import security
from qr_api.resources.data_models import QueryRequest, QueryResponse
from qr_api.resources.LLM_tools import generate_next_queries
from qr_api.resources.user_tools import notify_query
import os, logging

router = APIRouter()

# configure logging to track requests and errors
logger = logging.getLogger(__name__)

@router.post("/recommend-next-queries", response_model=QueryResponse, 
             summary="Get next query suggestions based on the current query and the user's profile")
def recommend_next_queries(
    request: QueryRequest,
    http_request: Request,
    token_payload: dict[str, Any] = Depends(security.require_app_scope),
    token: str = Depends(security.oauth2_scheme),
):
    context = request.context if isinstance(request.context, dict) else {}
    # The sub is the ID the DMM logs the queries under, and the one UP accepts for creating new users
    user_id = token_payload.get("sub") or context.get("user_id")
    
    # the request's correlation id (x-tracking-correlation); the log format adds it to every line
    correlation_id = _cid(http_request)
    logger.info("Recommendation request: user=%s query=%r", user_id, request.current_query[:80])


    # 1. Start the keyword refresh on UP (used from the next query on)
    notify_query(user_id, request.current_query, token, correlation_id)

    # 2. Suggestions from the current query + the profile as it is now
    next_queries = generate_next_queries(request.current_query, {**context, "user_id": user_id}, token=token, correlation_id=correlation_id)
    if next_queries is None:
        raise ApiError(502, "LLM_FAILED", "The LLM could not be reached or returned an invalid response")
    return QueryResponse(next_queries=next_queries)