# Maintenance

The service is part of the DataGEMS platform offered through an existing deployment, following the DataGEMS release and deployment procedures over a managed infrastructure along with the maintenance activities that are scheduled within the platform. The purpose of this section is not to detail the maintenance activities put in place by the DataGEMS team.

## Healthchecks

`GET /health` does not require authentication and answers `200 OK` as soon as the service is up, with the running version and the git commit it was built from. It can be used as a liveness check, and to see which version is deployed:

```bash
curl https://datagems-dev.scayle.es/qr/health
```

```json
{ "status": "ok", "version": "v2.0.0", "commit": "ac044925996fd2c8b76057d46c7fd44c61b9918b" }
```

A locally started service reports `"version": "dev"` and `"commit": "unknown"`. The Api root, `GET /api/v1`, also answers without authentication, with `{ "message": "API V1 is running", "endpoints": { ... } }`.

These checks do not cover the underpinning services. To also verify authentication end to end, call `POST /api/v1/authtest` with a valid token. To verify the LLM endpoint, a call to `recommend-next-queries` is needed.

In Kubernetes, the readiness of the container is checked with a TCP probe on port 5000.

## Versions & Updates

The service follows a semantic versioning scheme and structures versions as MAJOR.MINOR.PATCH:

* MAJOR (X.0.0): Breaking changes that are incompatible with previous versions.
* MINOR (X.Y.0): New features added in a backward-compatible way.
* PATCH (X.Y.Z): Bug fixes and security patches that do not affect compatibility.

Versions start from `v1.0.0`. The git tag, the Docker image tag and the GitHub milestone of a release all carry the same name, e.g. `v2.0.0`. A release is made as follows:

1. the issues and pull requests of the next release are collected in a GitHub milestone named `vNext`, labelled `breaking-change`, `enhancement` or `bug`
2. the version is chosen from what the milestone contains, and the milestone is renamed to it. Its description holds the release summary, and states breaking changes and the versions of other DataGEMS components it requires
3. a `vX.Y.Z` tag is pushed on `main`. This builds and publishes the matching Docker image, and publishes the GitHub Release with the release notes, as described in [Automations](automations.md)

Tags are never moved or deleted: a faulty release is fixed by a new PATCH release. The release notes of every version are on the repository's [Releases](https://github.com/datagems-eosc/query-recommender/releases) page.

The development deployment is updated with each release. Production is updated as part of the DataGEMS platform releases.

## Backups

The service is stateless and keeps no data of its own, so there is nothing to back up. The user profiles it reads are owned and backed up by the User Profiler.

## Troubleshooting

Troubleshooting is primarily done through the logs, described in the respective [logging](logging.md) section. Common symptoms and their usual causes are:

* **401 on every call**: the token is expired, or was issued by a different realm than `OIDC_ISSUER_URL`
* **403 `TOKEN_AUDIENCE` on every call**: the token audience does not include `query-recommender`. The client must request a token for this audience
* **403 `ROLE_MISSING` on every call**: the token carries none of the roles in `OIDC_ALLOWED_ROLES`. The user or client needs a DataGEMS realm role (`dg_user`, `dg_admin` or `dg_system`) in the DataGEMS AAI
* **502 `LLM_FAILED` on every call**: the LLM endpoint is unreachable, `LLM_TOKEN` is wrong, or TLS verification is failing (look for `CERTIFICATE_VERIFY_FAILED` in the logs). If the LLM answers `401` in the logs although the token in Vault is correct, the running pod still holds an older token: restart the deployment
* **Recommendations work but are never personalised**: look for User Profiler errors in the logs. Usually `USER_PROFILER_API_URL` is wrong, or the token is not accepted by the User Profiler (audience or roles)
