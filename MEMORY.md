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
| Private TIC status (beta3) | Five minutes per home, with error backoff |

Current-day measurements are requested in batches by home and fluid type, not individually for every circuit.

A home containing electricity circuits only generates approximately 120 private measurement requests per hour, plus contract refreshes and up to 12 private TIC status requests per hour per home in v1.3.9.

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

Regression tests cover retention at 78 and 90 minutes and expiration beyond 90 minutes. Existing Recorder gaps are not repaired retroactively. Longer-term validation of the 90-minute retention threshold and cloud publication latency remains an open investigation. Issue #27 remains open for publication latency and instantaneous power research; thanks to @wallearnaud62-arch for the report and diagnostic observations.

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

## Home Assistant compatibility

DeviceInfo tests use attributes and compare unset fields with the default
DeviceInfo instance. OAuth typing follows the HA 2026.12 base implementation
without changing authentication behavior. External dependency warnings have been observed; consult current logs for their status.

For permanent validation, support and release rules, see AGENTS.md and CONTRIBUTING.md. Consult the generated [COMPATIBILITY.md](https://github.com/minimicro34/ha-legrand-energy/blob/compatibility-report/COMPATIBILITY.md) for automated results rather than recording changing CI metrics here.

## TIC and catch-up investigation (2026-12-13)

Live beta2 comparison showed that the private homestatus response exposes tic_link_state=true, tic_version=-1 and a module timestamp on a working TIC installation; the OAuth-authenticated response omitted all three. The meaning of version -1 and exact timestamp semantics remain unverified. Version 1.3.9 retains only the private-session diagnostic. Repair criteria: five-minute private status polling, a previously connected meter, one fresh false observation opens a repair and one fresh true observation clears it, unknown/error/stale samples do not change the repair. No-TIC meters that never report true are not alerted. A real-hardware loss/recovery cycle was validated on beta3 on 2026-12-13 (see below). The undocumented timestamp semantics, behavior across other installations and API quota impact remain open.

Native history confirmed zero total with active circuits from the source point 2026-12-08 18:27:30 CET; 2026-12-10 native total was zero while five circuits totaled 14.208 kWh. At 2026-12-11 11:27:30 CET the native total reported 60,052 Wh in 1800 seconds, implying 120,104 W; the five circuits summed 410 Wh. This is a probable catch-up, not a conversion error. Version 1.3.9 only suppresses publication of suspect total interval-average power when a known contract and two immediately preceding aligned zero-total intervals with at least 100 Wh of measured circuit energy each corroborate a very large point (above 20 kW and three times contract power). No redistribution or deletion of native energy. The heuristic is deliberately conservative; missing contracts or incomplete evidence, including early after midnight, do not establish catch-up. The catch-up regression is verified with recorded native interval data in automated tests; a new real catch-up event has not been validated.

Card 1.0.11 and the native diagnostic connectivity binary sensor use the same per-home cached private TIC readings, with no additional cloud calls. The diagnostic distinguishes connected, disconnected after a previously observed connection, not detected, and unknown (including missing or stale status). Last checked is the local check time, not the physical transition time. The observed-connected flag is currently in memory except for an existing persistent repair; restart while disconnected before a repair is raised may prevent detection until the next valid connected observation. The private module timestamp semantics remain provisional.

Stable 1.3.9 (2026-12-13): card 1.0.11 adds theme-aware TIC status colors (success, error, secondary text, warning) without changing the state machine, polling or sensors. PR #36 was squash-merged with maintainer approval after successful automated checks and the hardware validation below. Stable manifest and consolidated changelog are on main; the signed release is initiated manually by the maintainer. Preserve the individual beta changelog sections beneath the consolidated stable entry.

### Real-hardware TIC validation (2026-12-13, Europe/Paris)

- Beta3 on the maintainer's physical EcoMeter: last connected poll at 19:14:27; physical disconnection reported around 19:17–19:18. First subsequent poll at 19:19:28 changed the native binary sensor to off (`tic_status=disconnected`), created one native warning Repair, and recorded one loss warning. The card and French repair translation displayed correctly.
- Physical reconnection reported around 19:20. First subsequent poll at 19:24:32 changed the sensor back to on (`tic_status=connected`) and automatically cleared the repair. The repair registry was empty on the independent read-only check at 19:25. No forced refresh or configuration changes were performed. Physical transition times are approximate; these observations validate loss and recovery at the first subsequent poll on this installation, not universal cloud latency.
- At 19:25, the energy reading was still from the 18:57:30 source interval. No new catch-up interval was observed during this test. Keep hardware loss/recovery validation distinct from the catch-up regression tests and the unverified timestamp semantics.

## Contract change monitoring (1.4.0-beta1)

The private getcontracts response already supplies zones and a weekly minute-offset timetable. Reuse hourly refreshes; never request additional contract data from a card or automation. Persist canonical complete snapshots per entry and home; compare semantic zone types/prices and weekly transitions, not raw IDs or ordering. Restore the last complete parsed contract and observation boundary before the first private API refresh after restart. The parsed contract is stored locally only, excluded from public attributes and event data. An incomplete successful response retains the hourly cadence; actual transport errors retain the existing retry policy. First observation is silent. A detected change timestamp is an observation, not a proven effective date; avoid reclassifying earlier points with the new timetable and use native prices/splits where complete. Weekly schedules from Home + Control are not independent Linky verification; seasonal fields and automatic update of custom contracts are unverified. Keep notification configuration outside the integration; the optional blueprint uses a persistent text helper for the latest acknowledged change, with documented retry limitations. Real hardware and blueprint import validation remain pending.

The English blueprint was imported and instantiated successfully on the maintainer's Home Assistant installation with persistent and mobile notifications enabled. A manual run on the initial contract stopped at the no-change condition without notification. In 1.4.0-beta2 the French variant uses the same inputs and acknowledgment behavior, with a separate import path. Retain the same helper and automation when switching language. Positive notification delivery and real contract changes remain unverified.

### Stable 1.4.0 preparation (2026-12-15)

The maintainer's physical EcoMeter loaded beta2 after a Core restart. The contract baseline and helper both remained `initial`; the French blueprint automation remained enabled and stopped at its no-change condition on startup and periodic checks. The expected HC schedule was present when HA restarted near a tariff boundary. No uninterrupted real tariff transition or changed contract has been verified. A French test message was rendered from isolated synthetic snapshots, and the HA persistent-notification and mobile action calls succeeded without modifying the live revision sensor, helper or contract; the maintainer subsequently confirmed the notification test was OK. This is a delivery test using simulated data, not a real supplier contract change. The stable candidate is a manifest/documentation consolidation of beta2, with no change to the card, contract algorithm or blueprints. Seasonal response semantics remain unverified and explicitly unsupported as an assumption. Maintain the existing automatic Compatibility workflow and verify the actual tested commit before claiming matrix results.

### Home Assistant Bluetooth test dependencies

On 2026-12-21, SPC FlexC's unchanged integration failed in the Home Assistant test fixtures after habluetooth 10 removed `habluetooth.util.recover_adapter`. The older official pytest environments patch this symbol even for non-Bluetooth integrations. Following [SPC FlexC PR #69](https://github.com/minimicro34/ha-spc-flexc/pull/69), use `pytest-homeassistant[bluetooth]` so each matching plugin selects its own Bluetooth dependencies instead of a project-wide habluetooth pin. Home Assistant corrected the fixture in [core #199287](https://github.com/home-assistant/core/pull/199287) and moved the session-wide Bluetooth requirements into the plugin's base dependencies in [core #199302](https://github.com/home-assistant/core/pull/199302). Changes to the compatibility workflow, development requirements, any Python file within the integration (including nested modules), or the integration manifest trigger the compatibility matrix on pull requests. Documentation-only and JavaScript-only changes do not trigger it by themselves. Runtime requirements, supported versions and coverage thresholds are unchanged.
