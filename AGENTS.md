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

The minimum Python coverage threshold is 90%. Prefer meaningful behavioral coverage over artificial tests.

Distinguish automated tests, maintainer observations and community hardware validation.

## Home Assistant compatibility policy

- The maintainer defines the supported minimum, currently Home Assistant 2026.11.0. Keep the fixed Minimum channel, `hacs.json` and user-facing documentation aligned; changing the support policy requires maintainer approval. Older versions outside the policy are not thereby proven incompatible.
- Stable tracks the latest stable release; Previous tracks the latest stable release of the preceding monthly series; Beta tracks the next published prerelease of a later monthly series. Baseline is the newest discovered matching stable pair, added conditionally when it is not already a target.
- Use matching Home Assistant and official `pytest-homeassistant` versions on Python 3.14. Normal CI uses Python 3.14 and Node.js 24.
- Compatibility discovery runs daily according to the schedule defined in `.github/workflows/compatibility.yml`. The workflow also supports manual dispatch and runs on pull requests that change the compatibility workflow. Manual and applicable PR runs execute the available matrix. Scheduled runs may skip tests when all available channel/HA targets have previously passed actual Python compatibility tests on the same commit. This does not verify the identity of every installed dependency.
- Consult the generated report and corresponding Actions jobs before claiming compatibility; verify the tested commit, versions and actual test execution. Distinguish PASSED, FAILED, NOT TESTED and SKIPPED. A skipped run is not a new successful validation.
- Matrix Python line coverage is informative, not a blocking threshold. Compare equivalent test suites and coverage scopes on the same commit; normal CI coverage gates remain authoritative.
- Preserve meaningful tests and keep warnings visible. Known external dependency warnings do not by themselves invalidate passing tests; investigate new or materially worsening warnings. Do not weaken tests or suppress warnings merely to obtain a passing CI.
- Automated compatibility, maintainer support policy and real-hardware validation are distinct. Never infer hardware validation from automated tests.

## GitHub and releases

- Use dedicated branches and focused pull requests targeting `main`. Keep unrelated changes separate.
- Make changes and merge only within the explicitly approved scope; obtain maintainer approval before expanding it. Verify the diff and exact latest PR head; wait for every applicable CI, Compatibility, Hassfest and HACS check to complete successfully, including documentation-only PRs. Do not treat unavailable matrix targets as tested.
- Use squash merges and preserve automatic branch deletion. Verify the resulting default-branch CI and branch deletion after merging.
- Preserve the existing Signed release workflow, GPG signing, permitted release branches, version/tag formats and release-note conventions. Follow the repository-specific release procedure; verify manifest, tag, changelog and validation requirements.
- A dry-run is mandatory when changing the signing or publication process. It is not mandatory for each release when the signed workflow is unchanged and already performs all necessary validation.
- Internal CI or documentation changes do not automatically require a new version. Do not publish releases or modify repository settings without maintainer approval.

## Knowledge maintenance

- `AGENTS.md`: persistent agent instructions and project rules.
- `MEMORY.md`: manually maintained technical decisions, verified observations, constraints and open investigations. Update it when significant publishable technical knowledge changes; record evidence and uncertainty. Preserve project-specific knowledge without duplicating the README, changelog, source code or contribution procedures.
- `CONTRIBUTING.md`: operational development, validation and release procedures.
- [`COMPATIBILITY.md`](https://github.com/minimicro34/ha-legrand-energy/blob/compatibility-report/COMPATIBILITY.md): automatically generated compatibility history on the dedicated `compatibility-report` branch, including tested commits, environment versions, statuses, available JUnit counts and measured coverage.

Do not copy changing CI results, test counts or measured coverage into AGENTS.md or MEMORY.md. Preserve historical technical evidence and required thresholds. Do not manually edit the generated compatibility report. Monitoring remains read-only.
