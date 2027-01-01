# Quality Assurance

Key aspects of the Quality Assurance checklist that DataGEMS services must pass have been defined in the processes and documents governing the platform development and quality assurance. In this section we present a selected subset of these that are directly, publicly available.

## Reproducible builds

The service dependencies are pinned in the `uv.lock` file of the code repository, and the Docker image is built from that lock file (`uv sync --frozen`). Every published image is tagged with the version tag of the commit it was built from. See [Automations](automations.md).

## Output validation

As the recommendations are produced by an LLM, the service does not trust its output. The LLM is asked to reply in a fixed JSON format, constrained with a JSON schema where the endpoint supports it. Every reply is then validated against that format, and the suggestions are cleaned (empty entries, duplicates and repeats of the current query are removed, and at most 3 are kept) before being returned. Replies that cannot be validated are reported to the caller as a `502 LLM_FAILED` instead of being passed on. See [Architecture](architecture.md).

## Testing

Automated tests are in the code repository under [qr_api/tests](https://github.com/datagems-eosc/query-recommender/tree/main/qr_api/tests), and run with [pytest](https://docs.pytest.org/). They use simulated tokens, so they need neither the DataGEMS AAI nor the LLM or the User Profiler:

* `test_authorization.py` checks the token checks described in [Security](security.md): accepted roles, a token without any DataGEMS role or without `realm_access`, and a token for another audience
* `test_errors.py` checks that errors follow the common format described in [Status & Error Codes](error-codes.md)
* `test_correlation.py` checks the [correlation id](error-codes.md#correlation-id): which header is used, and that the id is in the errors, in the logs and in the calls to the User Profiler

The tests are run locally before a release. They are not run automatically on each push yet.

Sample request payloads are kept in the same folder. They can be sent to a local or deployed instance to smoke test it, as shown in [Onboarding](onboarding.md).

The Streamlit demo described in [Onboarding](onboarding.md) can be used for manual, end to end testing against a local or deployed instance, including the User Profiler integration.
