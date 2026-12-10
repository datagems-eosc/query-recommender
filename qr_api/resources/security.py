"""
Bearer-token authentication against the DataGEMS Keycloak realm.

Adapted from data-model-management's dmm_api/resources/security.py: tokens are
verified with the realm's public keys (JWKS), then the audience is checked
against this API's client ID. The token is forwarded as-is to the User Profiler.
"""
import logging
import os
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
    OAuth2PasswordBearer,
)
from jose import JWTError, jwt
from pydantic import BaseModel, ConfigDict, StrictInt, StrictStr
from .errors import ApiError

logger = logging.getLogger(__name__)

OIDC_CLIENT_ID: str = os.getenv("OIDC_CLIENT_ID", "query-recommender")
OIDC_ISSUER_URL: str = os.getenv(
    "OIDC_ISSUER_URL", "https://datagems-dev.scayle.es/oauth/realms/dev"
)
OIDC_JWKS_URL: str = os.getenv(
    "OIDC_JWKS_URL", f"{OIDC_ISSUER_URL}/protocol/openid-connect/certs"
)

# A token is accepted if its audience contains any of these
OIDC_ALLOWED_AUDIENCES: list[str] = [
    a.strip() for a in os.getenv("OIDC_ALLOWED_AUDIENCES", OIDC_CLIENT_ID).split(",") if a.strip()
]
# Realm roles allowed to call this API
ALLOWED_ROLES: set[str] = {
    r.strip() for r in os.getenv("OIDC_ALLOWED_ROLES", "dg_user,dg_admin,dg_system").split(",") if r.strip()
}


HTTP_TIMEOUT_SECONDS = 10.0
JWKS_CACHE_TTL_SECONDS = int(os.getenv("JWKS_CACHE_TTL_SECONDS", "300"))
JWT_SIGNING_ALGORITHM = "RS256"

# Gives endpoints the raw token string, to forward to the next API (same as DMM)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")
_bearer_scheme = HTTPBearer(auto_error=False)
_jwks_cache = None
_jwks_cache_expires_at = 0.0

router = APIRouter()


class AuthTestRequest(BaseModel):
    """Input payload for the basic auth test endpoint (same shape as the other DataGEMS APIs)."""

    model_config = ConfigDict(extra="forbid")

    query: StrictStr
    k: StrictInt


async def _get_jwks() -> dict[str, Any]:
    """Return the realm's public keys, cached for JWKS_CACHE_TTL_SECONDS
    (so a key rotation can take up to that long to be picked up)."""
    global _jwks_cache, _jwks_cache_expires_at

    if _jwks_cache and time.time() < _jwks_cache_expires_at:
        return _jwks_cache

    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
        response = await client.get(OIDC_JWKS_URL)
        response.raise_for_status()
        _jwks_cache = response.json()

    _jwks_cache_expires_at = time.time() + JWKS_CACHE_TTL_SECONDS
    return _jwks_cache


async def require_valid_token(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
) -> dict[str, Any]:
    """FastAPI dependency: checks `Authorization: Bearer <token>` for a valid signature,
    issuer and expiry, and returns the decoded claims.
    Raises 401 for a missing/invalid token, 503 if the public keys cannot be fetched.
    The audience is checked separately by require_app_scope.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise ApiError(401, "TOKEN_MISSING", "Missing bearer token", "user")

    try:
        payload = jwt.decode(
            credentials.credentials,
            await _get_jwks(),
            algorithms=[JWT_SIGNING_ALGORITHM],
            issuer=OIDC_ISSUER_URL,
            options={"verify_aud": False},
        )
    except JWTError as exc:
        raise ApiError(401, "TOKEN_INVALID", "Invalid token", "user",
                       log=f"JWT validation failed: {exc}") from exc
    except httpx.HTTPError as exc:
        raise ApiError(503, "JWKS_UNAVAILABLE", "Could not verify the token: Keycloak keys unavailable",
                       log=f"Could not fetch JWKS from {OIDC_JWKS_URL}: {exc}") from exc

    return payload


async def require_app_scope(
    token_payload: dict[str, Any] = Depends(require_valid_token),
) -> dict[str, Any]:
    """FastAPI dependency: on top of require_valid_token, checks that one of OIDC_ALLOWED_AUDIENCES
    is in the token's audience (`aud` can be a string or a list) and that the token has one of
    ALLOWED_ROLES in realm_access.roles. Raises TOKEN_AUDIENCE or ROLE_MISSING (403)."""
    aud = token_payload.get("aud", [])
    audiences = aud if isinstance(aud, list) else [aud] if aud else []
    if not set(OIDC_ALLOWED_AUDIENCES) & set(audiences):
        raise ApiError(403, "TOKEN_AUDIENCE",
                       f"Token missing required audience: one of {', '.join(OIDC_ALLOWED_AUDIENCES)}", "user",
                       context={"requiredAudience": OIDC_ALLOWED_AUDIENCES, "tokenAudience": audiences})

    roles = (token_payload.get("realm_access") or {}).get("roles", [])
    if not ALLOWED_ROLES & set(roles):
        raise ApiError(403, "ROLE_MISSING", "The token has no role allowed to use this API", "user",
                       context={"allowedRoles": sorted(ALLOWED_ROLES)})
    return token_payload


@router.post("/authtest", summary="Check that a bearer token is accepted by this API")
async def authtest(
    payload: AuthTestRequest,
    token_payload: dict[str, Any] = Depends(require_app_scope),
):
    """Validate caller token (signature, issuer and audience) and echo minimal identity + request payload."""
    return {
        "authorized": True,
        "message": "Token is valid",
        "request": payload.model_dump(),
        "subject": token_payload.get("sub"),
        "username": token_payload.get("preferred_username"),
    }
