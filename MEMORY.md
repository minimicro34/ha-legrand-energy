# Technical memory

This document records implementation constraints, API observations and unresolved technical questions.

Baseline: integration version 1.3.7, reviewed on 2026-12-05.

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

## Home Assistant compatibility baseline (2026-12-05)

Official pytest-homeassistant on Python 3.14; HA 2026.11.3 and 2026.12.0
compatibility jobs passed. Normal CI: 241 tests, 93% coverage (minimum 80%).
Next beta NOT TESTED. Weekly matrix Thursday 06:30 UTC, manual and applicable PR runs.
DeviceInfo tests use attributes and compare unset fields with the default
DeviceInfo instance. OAuth typing follows the HA 2026.12 base implementation
without changing authentication behavior. External warnings remain visible.
