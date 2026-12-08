# Technical memory

This document records implementation constraints, API observations and unresolved technical questions.

## Architecture

- `api.py`: OAuth-authenticated API client and topology discovery.
- `private_api.py`: private Home + Control measurements and contracts.
- `base_api.py`: shared HTTP transport.
- `authentication.py` and `authentication_store.py`: authentication coordination and persistence.
- `coordinator.py`: periodic updates and per-home service orchestration.
- `measurement_service.py`: measurement collection, caching and aggregation.
- `contract_service.py`: electricity contract caching.
- `tariff_engine.py`: tariff calculations.
- `websocket.py`: cached history exposed to the bundled card.

Public OAuth2 and private session authentication are distinct, even when requests use the same API hostname.

## API request budget

Current nominal behavior:

| Operation | Frequency |
|---|---|
| Coordinator update | 30 seconds |
| OAuth-authenticated topology refresh | 15 minutes |
| Private current-day measurements | Every coordinator update |
| Private historical measurements | Startup and calendar-day change |
| Private electricity contract refresh | One hour |

Current-day measurements are requested in batches by home and fluid type, not individually for every circuit.

A home containing electricity circuits only generates approximately 120 private measurement requests per hour, plus contract refreshes.

Each additional fluid type or home increases private request volume.

Dashboard history requests use the local cache and do not initiate additional cloud requests.

These estimates exclude authentication renewal, startup, historical refreshes, explicit diagnostic operations and retries.

## Announced Netatmo rate-limit changes

Netatmo announced new webhooks on 2026-11-04.

The subsequent rate-limit announcement specifies:

- Previous limit: 500 requests per user per hour.
- New limit: 100 requests per user per hour.
- Existing integrations transition on 2027-03-01.

The applicability of this policy to private Home + Control sessions has not been established.

Do not assume that private endpoints are exempt or that they share the OAuth2 request counter.

If the quota is shared, the current nominal 30-second measurement polling exceeds 100 requests per hour even for a single electricity-only home.

Before changing polling behavior:

- Establish the actual rate-limit scope.
- Measure real request volume by authentication category.
- Check webhook coverage for EcoMeter measurements, topology and tariffs.
- Determine whether notifications can reliably indicate newly available measurements.
- Preserve historical retrieval and recovery after missed notifications.

Webhooks must not be assumed to replace historical measurement requests.

## Caching and recovery

Topology is cached for 15 minutes. Server failures can retain cached topology and activate progressive backoff.

Historical measurements are cached by calendar date, with a 15-minute retry delay after temporary failures.

Current-day measurement retry delays are 2, 5, 10 and 15 minutes.

Contract information is cached for one hour, with retry delays of 5, 15, 30 and 60 minutes after temporary failures.

Preserve last valid values during temporary API failures where appropriate.

Private rate-limit errors and authentication failures have dedicated handling.

Returning cached data does not establish that new measurements were received.

Review whether rate-limit handling requires a dedicated cooldown before the announced quota transition.

## Measurement semantics

Electrical power is calculated from interval measurements. It is not instantaneous power.

The private API uses five-minute current-day measurements and daily historical measurements.

The requested measurement scale does not guarantee that new data is published at that exact frequency.

Do not confuse polling frequency, measurement interval and cloud publication latency.

At midnight, distinguish a new day awaiting its first measurements from an API failure.

Do not display yesterday's consumption as today's consumption.

Preserve electricity, water and gas units and aggregation semantics independently.

## Average power availability — issue #27

Stable v1.3.8 extends MAX_AVERAGE_POWER_AGE_SECONDS from 60 to 90 minutes in helpers/measurement_processor.py, including cached measurement retention. Original source timestamps are preserved; freshness remains fresh through 10 minutes, delayed through 30 minutes, and old thereafter until expiry. No additional API calls. Readings older than 90 minutes remain unavailable.

Recorder investigation on 2026-12-07 (Europe/Paris) confirmed synchronized EcoMeter and heating circuit availability gaps at approximately 00:27, 01:27, 06:57, 15:57 and 18:27. All five investigated gaps began when source measurements exceeded 60 minutes and ended 10–18 minutes later. The underlying cloud publication delay is not yet fully explained. Native energy history remained complete in the evening comparison (42 half-hour periods, 22.544 kWh, zero rounded chart discrepancy).

First production validation on 2026-12-08: both sensors remained available across midnight. EcoMeter retained 870 W with source timestamp 2026-12-07 23:27:30 CET until 00:36:34 CET, when a new 1113.6 W measurement arrived (source 00:27:30 CET). The old reading reached 68.6 minutes without becoming unavailable. This avoided approximately nine minutes of missing history under the previous threshold.

Regression tests cover retention at 78 and 90 minutes and expiration beyond 90 minutes. Existing Recorder gaps are not repaired retroactively. Monitor the next 24–48 hours. Issue #27 remains open for publication latency and instantaneous power research; thanks to @wallearnaud62-arch for the report and diagnostic observations.

## Multiple homes

Version 1.3.7 introduced independent discovery and processing of homes containing EcoMeters.

Contract services, measurement caches and retry state are scoped to each home.

Homes without an EcoMeter are ignored.

Energy measurements must remain available when contract information is unavailable. Contract-dependent calculations must not use invented tariff values.

## Tariffs and history

Preserve native HP/HC measurements, daylight-saving transitions and unallocated energy.

Prefer native cached Home + Control history for charts.

Use Home Assistant Recorder statistics as a fallback.

Mark incomplete Recorder periods as partial.

The local WebSocket history interface must remain bounded and must not trigger private API requests.

## Open investigations

- Confirm whether the March 2027 rate-limit change applies to private sessions.
- Establish actual EcoMeter webhook capabilities.
- Evaluate polling optimization without unnecessarily increasing measurement latency.
- Investigate cloud publication delays independently from polling frequency.
- Review private rate-limit cooldown behavior.

The maintainer previously found webhook references for NLG but not NLE. This observation does not establish that NLE webhooks are unavailable.

A power-threshold notification in Home + Control is a possible research lead, not evidence that instantaneous power is available through the API.

## Validation and release continuity

`make check` includes Python coverage and JavaScript regression tests.

Preserve the existing signed release workflow, GPG signing and release-note conventions.

Wait for all applicable pull request checks before merging.

## Home Assistant compatibility

Use the official `pytest-homeassistant` plugin with Python 3.14.
DeviceInfo tests use attributes and compare unset fields with the default
DeviceInfo instance. OAuth typing follows the HA 2026.12 base implementation
without changing authentication behavior. External warnings remain visible.
Normal CI minimum coverage: 80%.

## Automated compatibility reporting

Daily compatibility discovery runs at 06:30 UTC for Stable, Previous, Beta, a fixed Minimum and conditional Baseline. The supported minimum is Home Assistant 2026.11.0, validated by the Minimum channel; this is a support policy, not proof that earlier versions are incompatible. Scheduled tests are conditional on available matching environments and previous successful tests for the current commit. Manual and applicable PR runs remain supported.

The automated [COMPATIBILITY.md](https://github.com/minimicro34/ha-legrand-energy/blob/compatibility-report/COMPATIBILITY.md) history on the dedicated branch records tested commits, HA/plugin versions, statuses and available JUnit counts. Distinguish PASSED, FAILED, NOT TESTED and SKIPPED. Compatibility reports include non-blocking Python line coverage of the integration. Compare equivalent test suites on the same commit across HA versions. Normal CI coverage thresholds remain authoritative. Consult the corresponding CI runs for current results and coverage; do not duplicate changing figures here.

Maintain this file manually for technical decisions, implementation constraints and hardware validation. Monitoring remains read-only.
