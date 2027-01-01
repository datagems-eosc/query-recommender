# Logging

The service writes its logs to standard output, where they are collected by the container runtime. In the DataGEMS cluster they can be read with the usual Kubernetes tooling, e.g. `kubectl logs -n univr deployment/query-recommender`.

## Log format

The service's own log lines have the format `<time> <level> [<correlation id>] <logger>: <message>`:

```
2027-01-01 15:17:07,500 INFO [b7e1c2f0-...] qr_api.resources.endpoints: Recommendation request: user=3f2e1d4c-... query='flights to Verona'
```

The correlation id is the one of the request the line belongs to: the value of its `x-tracking-correlation` header (sent by the DataGEMS gateway), or of `X-Correlation-ID`, or a new id. It is `-` for lines written outside a request, e.g. at startup. The same id is returned in `correlationId` of an error and sent to the User Profiler, whose log lines for the request carry it too. See [Correlation id](error-codes.md#correlation-id).

To follow one request:

```bash
kubectl logs -n univr deployment/query-recommender | grep <correlation id>
kubectl logs -n univr deployment/user-profiler | grep <correlation id>
```

## Access logs

Each request served is logged by uvicorn in its standard access log format, with the client address, method, path and status code. These lines do not carry the correlation id:

```
INFO:     10.0.0.12:53124 - "POST /api/v1/recommend-next-queries HTTP/1.1" 200 OK
```

## Troubleshooting logs

The service logs the conditions that are handled without failing the request, or that are hidden from the caller behind a generic error:

| Message | Meaning |
|---|---|
| `TOKEN_INVALID: JWT validation failed: ...` | A token was rejected (401). The message gives the reason, e.g. an expired signature |
| `User Profiler rejected the token for <user_id> (401/403): ...` | The User Profiler did not accept the forwarded token, so the recommendation was made without keywords. Usually means the token audience does not include the User Profiler, or the token has no DataGEMS role |
| `User Profiler call failed for <user_id>: ...` | The User Profiler could not be reached, or answered with an error, so the recommendation was made without keywords |
| `User Profiler did not accept the query for <user_id> (<status>): ...` / `Could not notify the User Profiler for <user_id>: ...` | The query notification failed, so the user's keywords are not refreshed for this query. The recommendation is not affected |
| `Could not reach models endpoint: ...` | The list of available LLM models could not be fetched, so the preferred model name was used as is |
| `Error while calling API: ...` | The LLM call failed (502 to the caller) |
| `LLM reply contains no JSON object: ...` | The LLM replied without any JSON (502 to the caller). The reply is included |
| `LLM reply does not match the expected schema: ...` | The LLM replied with JSON of the wrong shape (502 to the caller) |
| `WARNING: TLS certificate verification for the LLM API is disabled ...` | Printed at startup when `LLM_SSL_VERIFY=false` |

Errors with an internal cause, such as a failure to fetch the AAI public keys, are logged at WARNING level as `<CODE>: <details>`, and unexpected errors with their stack trace. The caller only receives the generic message, with the `correlationId` under which the details are logged.

The service does not currently produce structured (JSON) logs or emit accounting entries.
