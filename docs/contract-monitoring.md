# Electricity contract monitoring

Since 1.4.0-beta1, Legrand Energy compares complete electricity contracts received during the existing hourly private API refresh. No additional cloud calls are made. The first valid observation initializes the baseline silently. A changed canonical configuration is saved per home and integration entry before emitting `legrand_energy_contract_changed`. The Contract revision sensor exposes the latest change ID and old/new snapshots. Normal peak/off-peak transitions do not change that ID.

The Off-peak schedule sensor exposes a seven-day list (Monday first) of local wall-clock windows, with 24:00 denoting the end of a day. It represents the weekly timetable supplied by Home + Control, not an independent reading from the electricity distributor. A custom contract might need manual updates in Home + Control. Multiple seasonal calendars and future effective dates have not yet been established in the private API.

The integration restores the last complete contract before its first cloud refresh after restart and retains it when a refresh is incomplete or temporarily fails. An incomplete successful response retains the hourly cadence; transport errors use the existing retry policy. Observation time is not the supplier's effective date. After a detected change, historical points at or before observation are not relabeled using the new timetable. Periods spanning that observation use native costs only when complete; otherwise costs are unavailable. Today's HP/HC breakdown during a change uses complete native splits only. No raw energy is altered.

## Optional automation

Import [the blueprint](blueprints/contract_monitoring.yaml) using Settings → Automations & scenes → Blueprints → Import blueprint. Use the raw GitHub URL for the beta branch until the PR is merged; the canonical source URL points to main for subsequent reimports.

Create a dedicated Text helper (Settings → Devices & services → Helpers) with a maximum length of at least 32, without an initial value so HA restores its last state. If the helper has no valid state, set its value to `initial` once from Developer Tools → Actions. Select the Contract revision sensor for your EcoMeter and the helper. Enable HA persistent notification and/or custom notification actions independently. To send a Companion notification, add the mobile notification action and use `{{ contract_title }}` for title and `{{ contract_message }}` for message; add additional actions for other phones.

The blueprint compares the persisted latest revision with the helper after state changes, startup and every five minutes (local only). It acknowledges the revision after actions succeed. HA persistent notifications have a deterministic ID. A failure or crash between delivery and acknowledgment can cause retries or duplicate mobile delivery; a disabled automation may miss intermediate changes if several occur before it runs. The latest stored change may be notified once when the automation is first installed. No mobile service or device is hardcoded.

Hardware verification and seasonal response inspection are required before the stable release.
