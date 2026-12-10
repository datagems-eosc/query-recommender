# Error codes — Query Recommender

Every 4XX/5XX answer of the Query Recommender API has the common DataGEMS error body
(dg-feature-tracking#9):

```json
{
  "source": "query-recommender",
  "code": "LLM_FAILED",
  "visibility": "system",
  "message": "The LLM could not be reached or returned an invalid response",
  "context": {},
  "correlationId": "3f1c…",
  "causes": [],
  "detail": "The LLM could not be reached or returned an invalid response"
}
```

- `visibility`: `user` if the message can be shown to the end user, `system` otherwise.
- `correlationId`: taken from the `X-Correlation-ID` request header (max 64 characters) or generated; also returned in the `X-Correlation-ID` response header.
- `detail`: kept for older clients; it repeats `message` (for `VALIDATION_ERROR`, the FastAPI list `{loc, msg, type}`).

| Code | HTTP | Visibility | Meaning | What the caller should do |
|---|---|---|---|---|
| `TOKEN_MISSING` | 401 | user | No `Authorization: Bearer` header | Send a Keycloak token |
| `TOKEN_INVALID` | 401 | user | Bad signature, wrong issuer or expired token | Get a new token |
| `TOKEN_AUDIENCE` | 403 | user | `query-recommender` is not in the token's audience; `context` has the required and the token's audiences | Request a token with this API's audience |
| `JWKS_UNAVAILABLE` | 503 | system | Keycloak's public keys could not be fetched | Retry later |
| `VALIDATION_ERROR` | 422 | user | The body does not match the schema; `context.errors` lists `{field, message}` | Fix the request |
| `LLM_FAILED` | 502 | system | The LLM could not be reached or replied with invalid output | Retry later |
| `INTERNAL_ERROR` | 500 | system | Unexpected error (details only in the logs) | Report it with the `correlationId` |
| `HTTP_<status>` | any | system | Raised by the framework, e.g. `HTTP_404` for an unknown route, `HTTP_405` for a wrong method | Check URL and method |
| `ROLE_MISSING` | 403 | user | The token has no DataGEMS realm role allowed for this API (`dg_user`, `dg_admin`, `dg_system`); `context.allowedRoles` lists them | Ask an administrator to assign a DataGEMS role to the account |

The User Profiler is not a source of errors: if it cannot be reached, rejects the token or
does not know the user, the recommendations are generated without personalisation
(the problem is only logged).
