# Electricity contract monitoring

Since 1.4.0, Legrand Energy compares complete electricity contracts received during the existing hourly private API refresh. No additional cloud calls are made. The first valid observation initializes the baseline silently. A changed canonical configuration is saved per home and integration entry before emitting `legrand_energy_contract_changed`. The Contract revision sensor exposes the latest change ID and old/new snapshots. Normal peak/off-peak transitions do not change that ID.

The Off-peak schedule sensor exposes a seven-day list (Monday first) of local wall-clock windows, with 24:00 denoting the end of a day. It represents the weekly timetable supplied by Home + Control, not an independent reading from the electricity distributor. A custom contract might need manual updates in Home + Control. Multiple seasonal calendars and future effective dates have not yet been established in the private API.

The integration restores the last complete contract before its first cloud refresh after restart and retains it when a refresh is incomplete or temporarily fails. An incomplete successful response retains the hourly cadence; transport errors use the existing retry policy. Observation time is not the supplier's effective date. After a detected change, historical points at or before observation are not relabeled using the new timetable. Periods spanning that observation use native costs only when complete; otherwise costs are unavailable. Today's HP/HC breakdown during a change uses complete native splits only. No raw energy is altered.

## Optional automation

Import the [English blueprint](blueprints/contract_monitoring.yaml) or the [French blueprint](blueprints/contract_monitoring_fr.yaml) using Settings → Automations & scenes → Blueprints → Import blueprint. Both variants use the same inputs, triggers, notification actions and acknowledgment behavior. To change language, edit the existing automation, select the other blueprint and retain the same revision sensor, persistent helper and notification settings. Do not create a second active automation for the same revision sensor and helper.

Create a dedicated Text helper (Settings → Devices & services → Helpers) with a maximum length of at least 32, without an initial value so HA restores its last state. If the helper has no valid state, set its value to `initial` once from Developer Tools → Actions. Select the Contract revision sensor for your EcoMeter and the helper. Enable HA persistent notification and/or custom notification actions independently. To send a Companion notification, add the mobile notification action and use `{{ contract_title }}` for title and `{{ contract_message }}` for message; add additional actions for other phones.

The blueprint compares the persisted latest revision with the helper after state changes, startup and every five minutes (local only). It acknowledges the revision after actions succeed. HA persistent notifications have a deterministic ID. A failure or crash between delivery and acknowledgment can cause retries or duplicate mobile delivery; a disabled automation may miss intermediate changes if several occur before it runs. The latest stored change may be notified once when the automation is first installed. No mobile service or device is hardcoded.

### English blueprint preview

<p align="center"><a href="contract-blueprint-en.png"><img src="contract-blueprint-en.png" alt="English blueprint configuration fields" width="360"></a></p>

*Composite preview reconstructed from mobile editor captures; Home Assistant's surrounding interface is in French. Select your own sensor and helper before saving.*

## FAQ and troubleshooting

### Is the blueprint required?

No. The diagnostic sensors and card work without it. Import it only if you want notifications. The first valid contract establishes a silent baseline. A normal peak/off-peak transition is not a contract change. Updating the integration or changing blueprint language does not require deleting the helper.

### Why does the timetable differ from my Linky meter or supplier?

Check the electricity contract configured in Home + Control first. The card displays its weekly timetable; it does not read the distributor's timetable independently. Custom contracts may need manual updates in Home + Control. Seasonal calendars and future effective dates are not verified; do not assume the displayed timetable predicts those changes. The existing hourly private API refresh means an update is not necessarily immediate.

### Why is my revision initial, unavailable or unchanged?

`initial` means the first valid baseline exists and no subsequent change has been observed. An incomplete response or temporary API failure must not create a new revision. Cached data may still be displayed; inspect the revision sensor's response status and last check before reporting a discrepancy. A supplier-side change is only detectable when Home + Control supplies a changed, complete contract.

### Why did no notification arrive, or why did I receive one twice?

Check that the automation is enabled, the chosen sensor belongs to the correct EcoMeter, and its dedicated Text helper has a valid value. Use at least 32 characters of maximum length, no configured initial value, and initialize to `initial` only if no value has been restored. Do not reset a valid helper to test notifications. Select one or both notification channels and check the Companion app action and device permissions. Running the automation with no unacknowledged revision is expected to do nothing. To check delivery alone, send a clearly labeled test notification via Developer Tools → Actions, without changing the contract, revision sensor or helper. A successful service call is not proof of phone receipt. An interrupted or failed acknowledgment can cause retries or duplicate mobile messages; intermediate revisions may be missed while the automation is disabled.

### Can I switch blueprint language?

Import the other variant and edit the existing automation's blueprint selection while keeping the same sensor, helper and notification inputs. If the editor does not expose a blueprint selector, edit the automation YAML and change only `use_blueprint.path` to the installed path of the other variant. Do not run two automations for the same sensor and helper. Reimport a blueprint when a new version of its YAML is published; HACS integration updates do not automatically replace imported blueprints.

### Why are some costs or tariff splits unavailable after a contract change?

The observation timestamp is not an authoritative supplier effective date. Rather than recalculate older consumption with a new tariff, Legrand Energy uses complete native costs and splits where available and marks unsupported calculations unavailable. Native energy and existing Recorder history are preserved.

### What should I include in a GitHub issue?

Include Home Assistant and integration versions, the card version if relevant, the selected blueprint language if relevant, the observed behavior and local timestamp, whether Home + Control shows the same tariff, and sanitized diagnostics or automation traces. Never include credentials, tokens, cookies, account identifiers or personal information.

## Validation scope

Automated tests cover canonical contract changes, restart restoration, incomplete responses, historical tariff boundaries and both blueprint languages with all notification-channel combinations. On the maintainer's physical installation, beta2 loaded after restart, retained the same baseline and helper, showed the expected off-peak tariff at startup, and its automation stopped silently on startup and subsequent periodic checks. The English and French configurations were imported/installed and the French editor checked. A simulated message rendered successfully and both HA and mobile notification service calls succeeded independently. The maintainer confirmed that the notification test was OK. This does not constitute a real contract change. An uninterrupted real tariff transition, a real supplier contract change, and seasonal response behavior are not yet independently verified. These are known validation limits, not claims of support.

