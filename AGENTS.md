# Agent instructions

## Project context

Legrand Energy is a Home Assistant integration for Legrand with Netatmo EcoMeters, including electricity, water, gas, tariffs, costs and a bundled Lovelace card.

Before making changes, read:

- `MEMORY.md`
- `README.md`
- `CONTRIBUTING.md`
- `CHANGELOG.md`
- `SECURITY.md`

Treat the current implementation and tests as the source of truth for implemented behavior.

## Development rules

- Preserve the separation between OAuth2 and private Home + Control authentication.
- Minimize unnecessary cloud API requests.
- Preserve measurement batching, caching and retry backoff.
- Keep homes, EcoMeters, circuits, contracts and measurement caches correctly isolated.
- Never present interval-average power as instantaneous power.
- Preserve native measurement semantics, tariff calculations and calendar boundaries.
- Handle incomplete measurements without inventing historical data.
- Preserve entity identities, user configuration and Recorder continuity.
- Keep asynchronous operations non-blocking.
- Keep translations synchronized.

## API compatibility

Do not assume undocumented API behavior is stable.

Do not assume public and private API requests share the same rate-limit policy.

Validate API and webhook capabilities before changing the polling architecture.

Do not introduce additional cloud requests from routine dashboard rendering or navigation.

## Security

Never publish credentials, OAuth secrets, access tokens, refresh tokens, cookies, WebTokens or session identifiers.

Sanitize diagnostic exports, logs, screenshots and test fixtures.

Preserve automatic authentication renewal and existing credential storage boundaries.

## Frontend

The bundled card is maintained in:

`custom_components/legrand_energy/www/legrand-energy-card.js`

Preserve device-scoped discovery, native cached history, Recorder fallback, tariff breakdowns and incomplete-period indicators.

Add JavaScript regression tests for frontend behavior changes.

## Validation

Run:

```sh
make check
```

This includes Python compilation, formatting verification, linting, type checking, pytest with coverage and JavaScript regression tests.

The minimum Python coverage threshold is 80%. Prefer meaningful behavioral coverage over artificial tests.

Distinguish automated tests, maintainer observations and community hardware validation.

## GitHub and releases

- Use dedicated branches and pull requests.
- Keep functional and documentation-only changes separate.
- Wait for all applicable CI, Hassfest and HACS checks before merging.
- Use squash merges and automatic branch deletion.
- Preserve the existing Signed release workflow, GPG signing and release-note conventions.
- Do not publish releases or modify repository settings without maintainer approval.

## Knowledge maintenance

Record significant API observations, architectural decisions and compatibility findings in `MEMORY.md`.

Distinguish verified behavior from assumptions and open investigations.

Avoid duplicating existing documentation.

Keep the documentation roles distinct:

- `AGENTS.md`: persistent instructions for agents.
- `MEMORY.md`: manually maintained technical decisions, verified observations, constraints and open investigations.
- [`COMPATIBILITY.md`](https://github.com/minimicro34/ha-legrand-energy/blob/compatibility-report/COMPATIBILITY.md): automatically generated compatibility history on the dedicated `compatibility-report` branch.

Before claiming automated compatibility with a Home Assistant version, consult the report and corresponding GitHub Actions results, including the tested commit and actual test execution. Distinguish PASSED, FAILED, NOT TESTED and SKIPPED. A skipped run is not a new validation; automated tests do not establish hardware validation. Compatibility reports include non-blocking Python line coverage of the integration. Compare equivalent test suites on the same commit across HA versions. Normal CI coverage thresholds remain authoritative.

Do not duplicate changing compatibility results, test counts or measured coverage in `MEMORY.md` or `AGENTS.md`. Preserve lasting technical findings and required coverage thresholds. Do not manually edit the generated compatibility report. Monitoring remains read-only.
