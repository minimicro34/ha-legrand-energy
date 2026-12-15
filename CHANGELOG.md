# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog.

---

## [1.4.0] - 2026-12-15

### Added

- Monitor validated electricity contract changes (tariff option, subscribed power, prices and weekly timetable) during the existing hourly private Home + Control refresh, without additional cloud calls.
- Persist the latest complete contract and observed revision independently per home and integration entry. Initialize silently and emit `legrand_energy_contract_changed` only on a canonical configuration change, not on normal HP/HC transitions or changes in zone identifiers or ordering.
- Expose native Off-peak schedule and Contract revision diagnostic sensors, with local weekly windows, previous and current snapshots, and refresh status.
- Provide optional English and French contract-monitoring blueprints with independently selectable Home Assistant persistent notifications and mobile/custom actions, persistent acknowledgment and localized messages. Add two import buttons and bilingual setup and troubleshooting guides.

### Improved

- Update the bundled Lovelace card to **1.0.12** with weekly off-peak windows and contract-change diagnostics scoped to the selected EcoMeter, including cached/incomplete response indicators.
- Document the data source, hourly refresh, silent baseline, helper setup, language switching, notification delivery troubleshooting and historical tariff limitations.

### Changed

- Restore the last complete contract and historical observation boundary before the first private API refresh after restart. Retain the cached contract on incomplete responses or temporary transport errors.
- Preserve the hourly cadence for successful but incomplete responses and existing transport retry behavior.
- Preserve native energy and Recorder history. Do not reclassify historical points using the new timetable; use native costs and tariff splits where complete, otherwise report unavailable values.

### Tests

- Cover canonical contract comparison, unchanged/incomplete responses, weekly and midnight boundaries, daylight saving transitions, hourly refresh, per-home and per-entry persistence and restart restoration.
- Cover historical tariff boundaries, native energy and cost preservation, diagnostic sensors and selected-meter card isolation.
- Exercise both blueprint languages with HA's native schema, all notification-channel combinations, silent initialization, duplicate prevention, localized prices and weekly windows.
- Maintainer installation: beta2 loaded after restart with unchanged baseline/helper, expected HC tariff at startup, and silent startup and periodic automation checks. Both blueprint languages installed and French editor verified; simulated message rendered, both notification service calls succeeded independently, and the maintainer confirmed the notification test.

### Known limitations

- The weekly timetable comes from Home + Control, not an independent Linky or supplier reading. Seasonal calendars, future effective dates and automatic updates to custom contracts are not established.
- The observed change time is not a confirmed supplier effective date. Costs and tariff splits may be unavailable across a change when native data is incomplete.
- Optional notifications may retry or duplicate mobile delivery if acknowledgment fails. Intermediate revisions may be missed while the automation is disabled.
- A real supplier contract change and uninterrupted real tariff transition have not yet been independently verified on the maintainer's installation; the notification delivery test used simulated data and did not modify the real contract. See the [setup guide and FAQ](docs/blueprints/contract-monitoring.md).

---

## [1.4.0-beta2] - 2026-12-14

### Added

- Provide a French contract monitoring blueprint alongside the original English version, with localized configuration fields, descriptions and Home Assistant and mobile notification messages.
- Add separate English and French blueprint import buttons to the README and document how to switch language while preserving the existing automation and last acknowledged contract revision.

### Tests

- Exercise both language variants with the native Home Assistant automation schema, independent notification options, initial-state suppression and duplicate prevention.
- Cover localized contract changes, electricity prices and weekly off-peak windows while preserving the same acknowledgment behavior.

### Changed

- Keep the existing English blueprint path, integration polling, contract storage, energy calculations and bundled Lovelace card **1.0.12** unchanged.

---

## [1.4.0-beta1] - 2026-12-14

### Added

- Monitor changes to the electricity contract, including tariff option, subscribed power, prices and weekly timetable, using the existing hourly private Home + Control contract refresh.
- Persist the last complete contract and its latest observed revision independently for each home and integration entry. Initialize the first valid observation silently and emit `legrand_energy_contract_changed` only when the canonical contract changes, not on normal HP/HC transitions or changes to zone identifiers and ordering.
- Expose native Off-peak schedule and Contract revision diagnostic sensors, with Monday-to-Sunday local-time windows, previous and current contract snapshots, and refresh status.
- Provide an optional [contract monitoring blueprint](docs/blueprints/contract-monitoring.md) for Home Assistant persistent notifications and mobile or custom notification actions, independently selectable and combinable. Use a persistent helper to acknowledge the latest notified revision across restarts, without hardcoding notification services.
- Document the configuration and add a blueprint import button to the README.

### Improved

- Update the bundled Lovelace card to **1.0.12**. Display the selected EcoMeter's off-peak windows, including different schedules by weekday, and distinguish detected contract changes from cached or incomplete responses.
- Keep the new diagnostics and card scoped to the selected home and EcoMeter, without adding cloud requests.

### Changed

- Restore the last complete contract and historical observation boundary before the first private API refresh after restart. Retain the cached contract on incomplete responses or temporary transport errors.
- Preserve the hourly refresh cadence for successful but incomplete responses and the existing retry policy for transport failures.
- Protect historical tariff attribution after an observed contract change. Do not reclassify earlier measurements using the new timetable; retain native energy, costs and HP/HC splits where available and complete, rather than inventing missing historical values.

### Tests

- Cover canonical contract comparison, unchanged responses, weekly and midnight boundaries, local time across daylight saving transitions, incomplete contracts and hourly refresh behavior.
- Cover per-home and per-entry persistence, restoration after restart with an incomplete response or temporary API failure, and preservation of the historical observation boundary.
- Verify historical energy preservation and native cost and tariff split handling across a contract change.
- Exercise the optional blueprint with Home Assistant's native automation schema, independent notification options and persistent acknowledgment.
- Cover the new diagnostic sensors and Lovelace card, including selected-meter isolation, variable weekly schedules and unavailable or incomplete states.

### Known limitations

- The weekly timetable reflects Home + Control, not an independent Linky or supplier reading. Seasonal calendars, future effective dates and automatic updates to custom contracts are not yet established.
- The observed change time is not a confirmed tariff effective date. Costs and tariff splits may be unavailable for periods spanning an observed change when native data is incomplete.
- The optional blueprint may retry or duplicate mobile delivery if notification succeeds but acknowledgment fails; intermediate revisions may be missed while the automation is disabled.
- Real-world EcoMeter testing and blueprint import and notification testing on the maintainer's installation remain pending before the stable release.

---

## [1.3.9] - 2026-12-13

### Added

- Monitor the private Home + Control TIC link at most every five minutes per home. Create a native Home Assistant Repair on the first fresh disconnected observation after a previously observed connection, and clear it on the first fresh connected observation. Unknown, stale or failed observations do not create or clear repairs.
- Expose a native diagnostic connectivity binary sensor for each EcoMeter, with cached TIC status and last check time. Distinguish connected, disconnected, not detected and unknown states without additional cloud requests beyond the TIC monitor.
- Add the on-demand `legrand_energy.debug_history` action for bounded native electricity interval diagnostics on single-EcoMeter installations, distinguishing zero and missing measurements and reporting source interval durations.

### Improved

- Update the bundled Lovelace card to **1.0.11**. Display the selected EcoMeter's TIC state and last check time in Contract and diagnostics, with theme-aware green, red, neutral and amber status text.
- Extend the on-demand `legrand_energy.debug_homestatus` action to report response structure and explicitly allowed TIC fields without exposing module identifiers. Retain the private-session probe only after beta testing showed that the OAuth-authenticated response omitted the TIC fields. Leave normal OAuth authentication unchanged.

### Fixed

- Suppress probable catch-up interval-average power when an exceptionally large total reading exceeds both 20 kW and three times the known contract power, following two contiguous zero-total intervals with corroborating aligned circuit consumption. Preserve all measured energy, costs, native history and tariff attribution without redistributing measurements. Incomplete evidence does not establish catch-up.

### Tests

- Cover bounded historical diagnostics, timestamp validation, missing values, six electrical channels, diagnostic redaction and private-only status requests.
- Cover TIC loss and recovery, never-observed connections, missing or stale status, API error and quota backoff, persistent repair recovery, and coordinator integration with independent home routing.
- Reproduce the 60.052 kWh catch-up that would otherwise yield 120,104 W; verify preservation of energy, costs and history, recovery of normal power and conservative rejection of invalid or incomplete evidence.
- Cover native diagnostic sensors and Lovelace meter selection, all four TIC states and theme-aware colors, including unavailable sensor states.

---

[1.3.9]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.8...v1.3.9

---

## [1.3.9-beta3] - 2026-12-13

### Changed

- Keep the on-demand TIC diagnostic on the private Home + Control session only, after live comparison confirmed that the OAuth-authenticated response omitted the TIC fields.
- Remove temporary OAuth comparison code and retain the existing OAuth authentication and normal polling behavior.

### Added

- Monitor the private TIC link at most every five minutes per home, with a native Home Assistant Repair at the first fresh disconnected observation on a previously connected EcoMeter. Clear the repair at the first fresh connected observation.

- Card 1.0.10: expose the cached TIC link diagnostic in the contract and diagnostics section, with the last check time and a native diagnostic connectivity binary sensor per EcoMeter. No additional polling.

### Fixed

- Suppress probable catch-up interval-average power when a large total measurement follows two consecutive zero total intervals with aligned active electrical circuits. Retain all measured energy, costs, native history and tariff attribution.

### Tests

- Verify connected, disconnected and unknown TIC states, sanitized diagnostics, home isolation, and the absence of OAuth status requests during the private probe.
- Cover TIC polling and recovery, error backoff and conservative catch-up detection, including preservation of energy totals.
- Cover the diagnostic binary sensor, stale readings, and card selection across multiple EcoMeters.

---

## [1.3.9-beta2] - 2026-12-13

### Improved

- Extend the on-demand Home + Control status diagnostic with explicitly allowed TIC link state, TIC version and module timestamp for physical EcoMeters.
- Compare private-session and OAuth-authenticated status responses for the same home, reporting diagnostic failures independently.
- Preserve unknown status separately from a disconnected link. Do not expose module identifiers or add scheduled API calls.

### Tests

- Cover connected, disconnected and unknown TIC fields, malformed responses, and exclusion of bridged circuits and unrelated devices.
- Verify home-scoped OAuth requests, independent error handling, and sanitized comparison of both responses.

---

## [1.3.9-beta1] - 2026-12-13

### Added

- Add the on-demand `legrand_energy.debug_history` action for native historical electricity interval diagnostics on single-EcoMeter installations.
- Report native measurement rows, missing values and interval durations for investigating total/circuit discrepancies and catch-up readings.

### Improved

- Extend `legrand_energy.debug_homestatus` to report response field paths and types without logging payload values.

### Tests

- Cover date validation and UTC conversion, diagnostic redaction, bounded historical requests, missing or ambiguous meter topology, and batching of the six electrical channels without including water or gas.
- Verify that historical diagnostics preserve coordinator data and distinguish zero from missing measurements.

### Changed

- Keep routine polling, sensor calculations and the bundled Lovelace card unchanged.

---

## [1.3.8] - 2026-12-07

### Fixed

- Extend the maximum age of interval-average power from 60 to 90 minutes to reduce synchronized availability gaps during delayed measurement publication ([#27](https://github.com/minimicro34/ha-legrand-energy/issues/27)). Preserve the original source timestamp and existing freshness thresholds; readings older than 90 minutes remain unavailable. No additional API calls are introduced.

### Tests

- Cover delayed interval readings and cached power beyond 60 minutes, the 90-minute expiry boundary, and preservation of original timestamps and energy totals.

### Contributors

- Thanks to @wallearnaud62-arch for reporting [#27](https://github.com/minimicro34/ha-legrand-energy/issues/27) and sharing history graphs and measurement freshness attributes that prompted the investigation.

---

## [1.3.7] - 2026-11-30

### Added

- Multi-home and multi-EcoMeter discovery, retaining the home ID associated with each module.
- Independent contract retrieval, measurement caches and retry mechanisms for each home.
- Main sensors and devices for each EcoMeter, preserving existing entity unique IDs.
- Meter-specific cached history and an automatic EcoMeter selector in the bundled Lovelace card.

### Improved

- Scope Home + Control status, tariff and native price diagnostic probes to the appropriate homes.
- Update the bundled Lovelace card to **1.0.8**, remembering the selected Day, Week, Month or Year period across card recreation and app reopening, independently for each configured energy entity and title.
- Display all seven days of the calendar week, with weekday/date labels and empty slots for missing or future measurements.

### Fixed

- Handle incomplete or ambiguous electricity schedules without blocking setup ([#20](https://github.com/minimicro34/ha-legrand-energy/issues/20)).
- Preserve complete native electricity costs when contract information is unavailable, rather than reporting unknown costs as zero.
- Ignore obsolete chart responses when switching EcoMeters, including rapid A-to-B-to-A switching.
- Exclude projection and circuit entities from the EcoMeter selector; keep it hidden on single-meter installations.
- Keep a stable first-values placeholder during history retries in the first hour of a new calendar period.

### Tests

- Cover multi-home discovery, incomplete and malformed contracts, independent contract backoff and recovery, native cost completeness and period boundaries.
- Cover independent meter totals, home-scoped diagnostics and meter-specific WebSocket history routing.
- Cover meter selection, configuration isolation, out-of-order chart responses, single-meter selector visibility, calendar rollover and native history recovery.
- Cover period restoration after card recreation and graceful handling of blocked browser storage.
- Cover weekly calendar slots across month boundaries and daylight saving transitions, preserving measured HP/HC bars without inventing data.

### Contributors

- Thanks to [@wallearnaud62-arch](https://github.com/wallearnaud62-arch) for reporting [#20](https://github.com/minimicro34/ha-legrand-energy/issues/20), providing anonymized contract data and identifying the relationship between electricity contracts and the homes containing EcoMeters. This feedback helped shape the multi-home implementation. Thanks also for confirming that beta3 resolves the setup failure on an account with three Netatmo homes and one EcoMeter.

---

[1.3.7]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.6...v1.3.7

---

## [1.3.7-beta3] - 2026-11-30

### Fixed

- Lovelace card 1.0.7 keeps a stable first-values placeholder during history retries in the first hour of a new calendar period.

### Tests

- Cover weekly rollover, empty Recorder fallback and native history recovery.

---

## [1.3.7-beta2] - 2026-11-29

### Fixed

- Lovelace card 1.0.6 excludes projected consumption sensors from the EcoMeter selector, keeping the selector hidden on single-meter installations.

### Tests

- Reproduce the single-meter installation with projection and circuit entities.

---

## [1.3.7-beta1] - 2026-11-29

### Added

- Discover EcoMeters across multiple homes, retaining their home IDs.
- Isolate electricity contract and measurement services and retry caches by home.
- Create main sensors and devices for each EcoMeter without changing existing entity unique IDs.
- Add an EcoMeter selector and meter-specific cached history to Lovelace card 1.0.5.

### Fixed

- Handle incomplete or ambiguous electricity schedules without blocking setup ([#20](https://github.com/minimicro34/ha-legrand-energy/issues/20)).
- Avoid reporting unknown electricity costs as zero.

### Tests

- Add regression coverage for incomplete contracts, independent home routing and card switching.

---

## [1.3.6] - 2026-11-29

### Improved

- Add progressive retry backoff for electricity contract requests after private API failures, including HTTP 5xx and network errors: 5, 15, 30 and 60 minutes (capped at 60 minutes).
- Retain the last valid electricity contract during failures and restore normal hourly refresh after recovery.
- Shorten private authentication warnings and report the approximate next scheduled update interval, without changing authentication or rate-limit handling.
- Log contract recovery and the retry delay to improve troubleshooting.

### Development

- Require quality checks, HACS and Hassfest validation before signed releases.
- Generate release validation metrics from the tested commit's quality log and coverage JSON artifact.
- Validate manifest/tag consistency and prerelease flags; preserve generated release notes and support local signed dry-run tags.

### Tests

- Add regression tests for contract caching, progressive retry intervals, server and network errors, recovery, authentication and rate-limit exceptions, and the dynamic authentication warning.

---

[1.3.6]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.5...v1.3.6

---

## [1.3.5] - 2026-11-26

### Fixed

- Resolve the Home Assistant 2026.12 `DeviceInfo` deprecation by assigning `via_device_id` as a dataclass attribute, while retaining compatibility with older dictionary-based versions.
- Preserve parent-device relationships between the EcoMeter and its circuits.

### Tests

- Add parameterized regression coverage for dictionary-based and dataclass-based DeviceInfo, with and without a registered parent device.

---

[1.3.5]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.4...v1.3.5

---

## [1.3.4] - 2026-11-17

### Improved

- Added progressive retry backoff for temporary HTTP 5xx failures when refreshing private `/homesdata` topology: 15, 30, then 60 minutes (capped at 60 minutes).
- Preserved the last successfully cached home topology during temporary server failures without extending its successful-refresh timestamp.
- Restored normal 15-minute topology refresh automatically after the private API recovers.
- Reduced repetitive failure logs while retaining a warning on the first failure and an informational recovery message.

### Fixed

- Exposed HTTP status and private API error code for targeted server-error handling without changing authentication or non-5xx error behavior.

### Tests

- Added regression coverage for successive HTTP 5xx failures, backoff intervals, cached-topology reuse, recovery, and uncached or non-5xx errors.

---

[1.3.4]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.3...v1.3.4

---

## [1.3.3] - 2026-11-15

### Added
- Restored native Home + Control cached interval history for Day, Week, Month, and Year charts, with native HP/HC measurements and authenticated WebSocket access.
- Added a read-only `legrand_energy.debug_tariff_fields` action for investigating private Netatmo tariff and daily electricity fields.
- Added source timestamps, measurement age, and freshness information for interval-average power sensors.
- Added estimated electricity costs to chart tooltips using current HP/HC contract rates (not historical billed prices).
- Added an estimated average power for the unmonitored **Reste de la maison** circuit, calculated from the whole-house and measured-circuit average powers only when readings are available and synchronized.

### Changed
- Updated the bundled Lovelace card to **1.0.4** with native-history charts, clearer fallback information, power freshness indicators, and interactive HP/HC tooltips.
- Retained recent valid average-power measurements for up to 60 minutes during temporary private API failures, without extending their source timestamps.
- Restricted detailed current-day API measurement diagnostics to DEBUG logging.
- Limited push-triggered GitHub Actions checks to `main` to avoid duplicate runs alongside pull-request checks.
- Refresh the cached private `/homesdata` response every 15 minutes with `sync_measurements=true` to investigate whether EcoMeter measurements synchronize without opening Home + Control, while preserving existing five-minute measurement polling.

### Fixed
- Recovered native cached history promptly after a temporary Home Assistant Recorder fallback.
- Stabilized the Day chart after midnight: previous-day consumption is not displayed as current-day consumption while awaiting the first new measurements.
- Restored HP tooltip interaction on stacked chart overlays and corrected singular wording for one chart period.
- Improved handling of stale, invalid, future-dated, or incomplete average-power measurements.

### Tests
- Expanded Python and JavaScript regression coverage for native history, tariff diagnostics, cached power, fallback recovery, and card interactions.
- Home Assistant testing confirmed automatic arrival of the first post-midnight readings and matching HP/HC energy and estimated costs against Home + Control.

### Beta 13 — Periodic Home + Control measurement synchronization

#### Changed
- Refresh the cached private `/homesdata` response every 15 minutes with `sync_measurements=true` instead of retaining it indefinitely, to investigate whether EcoMeter readings synchronize without opening Home + Control.
- Preserve existing five-minute `gethomemeasure` polling, entity identifiers, and energy calculations.

#### Tests
- Add regression coverage for cache reuse before expiry, periodic refresh after 15 minutes, and explicit `force_refresh=True` behavior.

### Beta 12 — Midnight display stabilization

#### Added
- Added estimated euro costs to chart tooltips using the configured HP/HC contract rates, without treating current prices as historical billed prices.

#### Improved
- Updated the bundled Lovelace card to version `1.0.4`.
- Enabled HP segment tooltips on hover and click, matching the existing HC behavior.

#### Fixed
- Stabilized the Day chart's empty state before the first current-day measurements become available.
- Corrected singular wording for a single chart period.
- Restored HP tooltip interaction on the stacked chart overlay without adding duplicate keyboard-focusable bars.

#### Tests
- Added JavaScript regression assertions for HP overlay interactions.
- Expanded coordinator regression coverage for tariff, Home + Control, and native price diagnostics.

### Beta 11 — Daily native HP/HC diagnostics

#### Added
- Logged native daily electricity and price totals to help investigate HP/HC mapping in the private Netatmo response.

#### Changed
- Kept diagnostic output separate from energy and tariff attribution used by sensors and charts.

### Beta 10 — Native Netatmo tariff diagnostics

#### Added
- Extended `legrand_energy.debug_tariff_fields` to inspect raw private `gethomemeasure` electricity and price fields (`sum_energy_elec`, `sum_energy_elec$0/$1/$2`, and `sum_energy_price$0/$1/$2`).
- Logged per-day availability, timestamps, and representative first and last non-null price rows.

#### Improved
- Used UTC-aware timestamps and cleaned up the read-only diagnostic output.

#### Changed
- Kept native HP/HC price mapping unassigned until verified against actual API responses; no change to sensor energy, cost calculations, or tariff attribution.

### Beta 9 — Tariff and midnight diagnostics

#### Added
- Registered the `legrand_energy.debug_tariff_fields` Home Assistant action.
- Added INFO-level tariff-field and midnight diagnostic reporting for investigating the private API response.

#### Changed
- Kept diagnostic collection read-only.

### Beta 8 — Recorder fallback recovery

#### Fixed
- Retried cached Netatmo history promptly after Recorder fallback rather than waiting indefinitely.
- Avoided scheduling a recovery retry when the integration entry was unknown.
- Displayed the Recorder recovery notice only when native history was eligible.

#### Improved
- Made the fallback source more explicit in the Lovelace card.

### Beta 7 — Current-day measurement diagnostics

#### Added
- Added safe current-day API and decoder count diagnostics to investigate delayed native measurements.

#### Changed
- Restricted detailed current-day API counts to DEBUG logging.
- Simplified diagnostic metadata without exposing private measurements or credentials.

### Beta 6 — Native history restoration

#### Added
- Restored Netatmo / Home + Control cached interval history as the preferred source for Day, Week, Month, and Year charts.
- Restored authenticated cached-history WebSocket access, interval serialization, and native HP/HC measurements.

#### Improved
- Kept Home Assistant Recorder as fallback when the integration cache is unavailable or empty, and retried native history after startup.
- Updated the bundled Lovelace card to version 1.0.2.

#### Tests
- Python and JavaScript regression tests cover native history.

### Beta 5 — Average-power freshness and resilience

#### Added
- Exposed source timestamps, measurement age, and freshness attributes for average-power sensors.
- Displayed average-power freshness in the Lovelace card and introduced an independent card version (1.0.1).
- Added regression tests for cached averages, expiry boundaries, and invalid timestamps.

#### Changed
- Retained the last valid average-power reading for up to 60 minutes without extending its source timestamp.
- Restricted GitHub Actions push triggers to `main` to avoid duplicate runs alongside pull-request checks.

#### Improved
- Preserved recent cached average power during temporary API failures and missing measurement intervals.
- Improved validation of stale, future-dated, and incomplete cached readings.

#### Fixed
- Prevented total and circuit average-power sensors from becoming unavailable while recent valid readings still exist.

### Beta 4 — Native interval processing

#### Changed
- Updated native measurement history and private measurement decoding used by the integration and card.
- Updated the energy-series processing and current-day history handling.

#### Tests
- Added or updated regression tests for the private measurement decoder, measurement history, and Lovelace card.

### Beta 3 — Measurement-history reliability

#### Fixed
- Adjusted coordinator and measurement-history handling for native interval updates.

#### Tests
- Updated measurement-history regression tests.

### Beta 2 — Lovelace card refinement

#### Changed
- Refined the bundled Lovelace card's display behavior.

#### Tests
- Updated Lovelace card regression tests.

### Beta 1 — Native history groundwork

#### Added
- Introduced integration-side native measurement history support, WebSocket handling, and diagnostics for the 1.3.3 beta series.
- Added regression coverage for measurement history, WebSocket, diagnostics, and Lovelace chart behavior.

#### Changed
- Updated the coordinator, measurement service, and Lovelace card to support native-history experimentation.

---

[1.3.3]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.2...v1.3.3

---

## [1.3.2] - 2026-11-04

### Changed

- Clarified the Day chart footer when Legrand's daily total exceeds the energy covered by Recorder statistics.
- Distinguished unavailable or non-comparable Recorder history from N/R energy, which remains reserved for measured deltas spanning missing five-minute samples.
- Kept chart energy calculations and existing entity identifiers unchanged.

### Tests

- Added a JavaScript regression test for an uncovered Recorder history gap.

---

[1.3.2]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.1...v1.3.2

---

## [1.3.1] - 2026-11-04

### Added

- Regression tests for Week and Month chart calendar axes.
- Automated regression test ensuring English translations remain synchronized with `strings.json`.
- Regression tests for initial device registration, missing parent lookup, and authentication session lifecycle.

### Fixed

- Week chart now displays all seven calendar days, including days without Recorder statistics.
- Month chart now displays all 28, 29, 30, or 31 calendar days.
- Improved Month chart date label spacing while preserving the final calendar day's label.
- Missing Recorder measurements are no longer represented as zero consumption.
- Restored English translations for `average_power` and `circuit_average_power` sensors.
- Fixed EcoMeter device registration during initial setup, preventing missing-parent errors on first installation.
- Fixed circuit parent device lookup when the parent is not yet registered, preserving existing entity identifiers and Recorder history.
- Fixed Home Assistant-managed aiohttp sessions being closed during private authentication and reconfiguration.

---

[1.3.1]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.3.0...v1.3.1

---

## [1.3.0] - 2026-10-25

Cumulative changes since 1.2.0, including the full beta development and final stabilization.

### Added

- Bundled **Legrand Energy Lovelace card**, with an energy/power/cost/tariff summary, Day/Week/Month/Year charts, contract information, and expandable Circuits and Diagnostics panels.
- Automatic JavaScript resource serving and registration for storage-managed Home Assistant dashboards, without a separate HACS card repository.
- Automatic EcoMeter and circuit entity discovery through Home Assistant's entity registry, including renamed sensors and multiple EcoMeters.
- Real Recorder-based **HP/HC** consumption breakdown and stacked chart bars, rather than estimating energy from tariff change times alone.
- Five-minute Recorder aggregation into **30-minute Day bars**, with hourly fallback when fine-grained statistics are unavailable.
- Explicit gray **N/R** bar and missing-interval information for energy that cannot safely be attributed to a half-hour.
- Average-power entities for the main EcoMeter and individual electrical circuits, calculated from measured energy and interval duration rather than presented as instantaneous power.
- Sanitized Home + Control status diagnostic service for troubleshooting without logging private credentials.
- JavaScript Lovelace regression tests and broader Python tests integrated into `make check` and GitHub Actions CI.

### Changed

- Improved chart layout, time and kWh axes, interactive tooltips, responsive card grid sizing, and preservation of expanded sections across state updates.
- Improved Day charts for 24/25-hour daylight-saving days, including distinct labels for both occurrences of 02:00 during the autumn clock change.
- Displayed the current tariff and next change more clearly, with contract energy prices shown to four decimal places.
- Added first-hour live energy fallback when Recorder has not yet populated the first chart bucket.
- Kept all twelve months visible in Year view, leaving months with unavailable statistics blank rather than displaying false zero consumption.
- Aligned Recorder monthly cumulative deltas and HP/HC splits with their calendar months, and calculated the ongoing partial month separately from daily statistics.
- Refined circuit labels and circuit energy/cost breakdown, without mixing devices belonging to different EcoMeters.
- Preserved historical energy totals while avoiding stale average-power readings after failed private measurement updates.
- Preserved measurement interval metadata and improved midnight/current-day consumption handling.

### Fixed

- Corrected Recorder timestamps reported in seconds or milliseconds, and included the preceding statistics bucket so the first visible delta is not lost.
- Prevented consumption spanning missing five-minute samples from being assigned to a fictitious time slot or counted twice across overlapping history loads.
- Improved fallback handling when Recorder has no fine-grained data, and synchronized HP/HC aggregation with the selected statistics period.
- Corrected monthly HP/HC alignment, missing-current-month behavior, and duplicated or shifted values in Year view.
- Improved private authentication cookie isolation by using dedicated HTTP sessions for private sign-in and API requests.
- Redacted credentials, tokens, cookie values, and location coordinates from diagnostics and removed sensitive token fragments from logs.

### Internal

- Added automated coverage for Home Assistant setup, OAuth/private authentication, entity discovery, power conversion, Recorder charts, missing samples, DST, monthly boundaries, and diagnostics privacy.
- Enforced at least 80% Python test coverage and expanded CI, Hassfest, and HACS validation checks.
- Removed temporary private-measurement and historical-availability debug probes used during beta investigation; they are **not** part of the shipped integration.

### Final stabilization fixes

- Recover the first recorded month of the year chart from daily Recorder cumulative statistics when its monthly predecessor is unavailable and a complete daily baseline exists, without shifting later months or inventing missing readings. Leave the month blank when the first-day baseline or completed-month evidence is missing. Recover HP/HC values when their daily statistics are available.
- Subtract separately displayed, unallocated N/R energy from the Day chart's **remaining difference**, avoiding a misleading discrepancy when Recorder has missing five-minute samples.
- Visually separate the non-temporal **N/R** bar and its axis label from the final time-of-day bar.
- Display a first month with mid-month Recorder history as an explicitly marked **partial** gray bar, showing its first recorded date in the tooltip instead of claiming a full-month total.

### Tests and documentation

- Add regression tests for first-month reconstruction, preservation of subsequent monthly HP/HC values, N/R spacing, and day-total reconciliation.
- Clarify automatic Lovelace resource registration, optional manual setup, Recorder history limitations, and N/R behavior.
- Add six README screenshots: **Day, Week, Month, Year, Circuits, Diagnostics**, stored under `docs/`.

### Notes

- The Lovelace card reads Home Assistant Recorder statistics and does not import old Home + Control measurements into Recorder.
- A blank month means the available statistics do not justify a consumption value; a gray partial-month bar includes only recorded consumption and does not estimate missing days. An unallocated N/R amount cannot safely be assigned to a specific time slot.
- Final Home Assistant validation confirmed: Day, Week, Month, and Year energy totals match the Legrand website. The Year chart begins in July because earlier Home Assistant Recorder history is unavailable, while the annual total remains consistent with Legrand.

---

[1.3.0]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.2.0...v1.3.0

---

## [1.2.0] - 2026-08-29

### Added

- Added native Home Assistant reconfiguration for Netatmo / Home + Control email and password.
- Added OAuth2 reauthentication when the Netatmo authorization becomes invalid.
- Added automated tests covering configuration, reconfiguration, and OAuth2 reauthentication flows.

### Changed

- Replaced the private authentication Options Flow with Home Assistant's native config entry reconfiguration flow.
- Private Home + Control authentication data is now stored and updated directly in the config entry.
- Reconfiguration now validates the new Home + Control credentials before updating and reloading the integration.
- OAuth2 reauthentication updates the existing config entry while preserving private Home + Control authentication data.
- Updated authentication documentation to distinguish OAuth2 Application Credentials from Home + Control account credentials.

### Fixed

- Prevented duplicate config entry reloads caused by combining an update listener with config flow reload methods.
- Improved compatibility with Home Assistant 2026.12, where the previous double-reload pattern is no longer supported.

### Internal

- Removed the legacy `LegrandEnergyOptionsFlow`.
- Removed the manual config entry update listener used by the previous Options Flow.
- Added unit and Home Assistant framework tests for the authentication flows.

[1.2.0]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.1.0...v1.2.0

---

## [1.1.0] - 2026-08-04

### Added

- Added automatic detection of water and gas modules.
- Added support for cold water, hot water, and gas measurements.
- Added daily, weekly, monthly, and yearly fluid consumption entities.
- Added water and gas cost entities when price data is available from Home + Control.
- Added generic fluid measurement types, models, processing helpers, and private API measurement handling.
- Added a generic decoder for electricity, water, and gas responses.
- Added reusable retry backoff helper shared by historical and current-day private measurement updates.
- Added progressive retry backoff for current-day private measurements (2, 5, 10 and 15 minutes).
- Added automatic retry backoff for historical private measurements.
- Added recovery logs when private measurements become available again.
- Added English and French translations for water and gas entities.
- Added automated tests for fluid type detection, decoding, processing, retry backoff, and data access.

### Changed

- Generalized private measurement requests to support electricity, water, and gas.
- Extended the measurement service and coordinator to store fluid measurements separately from electricity.
- Updated module discovery to classify electricity, water, and gas circuits.
- Updated the sensor platform to expose entities according to each module's fluid type.
- Cached historical private measurements continue to be refreshed only when needed.
- Cached measurements remain available while waiting for the private API to recover.
- Reduced repeated calls to the Home + Control private API during temporary outages.
- Gas values reported by Home + Control in dm³ are exposed as litres for Home Assistant compatibility.

### Fixed

- Prevented repeated private API requests every polling cycle during prolonged timeouts or connection failures.
- Improved resilience when Home + Control private measurements temporarily return timeouts, connection resets, or backend errors.
- Improve OAuth2 setup robustness.
- Automatically retry setup when Netatmo OAuth servers are temporarily unavailable.
- Trigger Home Assistant reauthentication when OAuth refresh fails with an authentication error.

### Internal

- Preserved the existing electricity measurement and tariff pipelines.
- Added reusable fluid measurement architecture for future supported resources.
- Refactored the private measurement decoder for improved readability and maintainability.

[1.1.0]: https://github.com/minimicro34/ha-legrand-energy/compare/v1.0.6...v1.1.0

---

## [1.0.6] - 2026-08-04

### Changed

- Cached historical (`scale=1day`) private measurements in memory.
- Historical measurements are refreshed only at startup and after a calendar day change.
- Current-day (`scale=5min`) measurements continue to refresh every coordinator update.
- Refactored the private measurement decoder for improved readability and maintainability.

### Improved

- Significantly reduced calls to the Home + Control private measurement endpoints.
- Reduced the risk of HTTP 500/502 errors caused by repeated historical requests.
- Expanded unit test coverage for measurement caching and private response decoding.

---

## [1.0.5] - 2026-08-03

### Fixed

- Fixed parsing of `gethomemeasure` responses using the compact `sum_energy_elec` format.
- Added automatic fallback between total energy (`sum_energy_elec`) and tariff-specific values (`sum_energy_elec$0/$1/$2`).
- Improved compatibility with different Legrand Energy API response formats.

---

## [1.0.4] - 2026-08-02

### Changed

- Improved Netatmo private authentication refresh reliability.
- Improved handling of expired private authentication sessions.
- Better recovery after temporary HTTP 401/403 responses.
- Better handling of Netatmo API rate limits.
- Improved resilience by keeping cached data during temporary private API failures.
- Improved debug logging for authentication troubleshooting.
- Internal code cleanup and refactoring.

### Fixed

- Prevent unnecessary configuration failures caused by temporary private authentication errors.
- Various stability improvements.

---

## [1.0.3] - 2026-08-01

### Added

- Daily, monthly and yearly energy and cost projections.

### Changed

- Automatic cleanup of legacy entity identifiers.

### Fixed

- Removed the redundant peak-hours binary sensor that appeared as an unnamed entity.
- Preserved the useful off-peak-hours binary sensor.

---

## [1.0.2]

### Added

- Electricity contract information.
- Current tariff detection.
- Current electricity price.
- Next tariff change.
- Daily, weekly, monthly and yearly energy consumption.
- Daily, weekly, monthly and yearly cost calculation.
- Energy Dashboard compatibility.

### Changed

- Improved circuit discovery.
- Improved diagnostics support.

---

## [1.0.1]

### Added

- Initial public release.
- OAuth2 authentication.
- Automatic EcoMeter discovery.
- Automatic circuit discovery.
- Automatic OAuth token refresh.
- Automatic private Netatmo session management.
