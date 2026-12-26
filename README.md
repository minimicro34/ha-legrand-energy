# Legrand Energy

> Bring your Legrand with Netatmo EcoMeter into Home Assistant with native electricity, water, gas and cost monitoring, including interval-average electrical power (not instantaneous readings).

<p align="center">

[![GitHub Release](https://img.shields.io/github/v/release/minimicro34/ha-legrand-energy)](https://github.com/minimicro34/ha-legrand-energy/releases)
[![CI](https://github.com/minimicro34/ha-legrand-energy/actions/workflows/ci.yml/badge.svg)](https://github.com/minimicro34/ha-legrand-energy/actions/workflows/ci.yml)
[![Hassfest](https://github.com/minimicro34/ha-legrand-energy/actions/workflows/hassfest.yml/badge.svg)](https://github.com/minimicro34/ha-legrand-energy/actions/workflows/hassfest.yml)
[![HACS](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5.svg)](https://www.home-assistant.io/)
[![Compatibility report](https://img.shields.io/badge/Compatibility-Report-41BDF5.svg)](https://github.com/minimicro34/ha-legrand-energy/blob/compatibility-report/COMPATIBILITY.md)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-☕-FFDD00?logo=buymeacoffee&logoColor=000000)](https://buymeacoffee.com/minimicro34)
[![License](https://img.shields.io/github/license/minimicro34/ha-legrand-energy)](LICENSE)

</p>

⚡ Electricity • 💧 Water • 🔥 Gas • 💶 Costs • 📈 Projections

---

Legrand Energy is a custom Home Assistant integration for the **Legrand with Netatmo EcoMeter**.

It automatically discovers your electrical, water and gas circuits and provides native Home Assistant entities for:

- ⚡ Electricity consumption
- 💧 Water consumption
- 🔥 Gas consumption
- 💶 Cost monitoring
- 📈 Consumption projections
- 🔌 Per-circuit monitoring
- 🏠 Contract and tariff information
- 🩺 TIC connectivity diagnostics and automatic Home Assistant Repairs

> **Note**
>
> This integration uses both the official Legrand APIs and the private Home + Control API to expose data that is not available through the public API alone.

---

## Contents

- [Features](#features)
- [Known limitations](#known-limitations)
- [Supported devices](#supported-devices)
- [Compatibility](#compatibility)
  - [Home Assistant compatibility testing](#home-assistant-compatibility-testing)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Available entities](#available-entities)
- [API rate limits](#api-rate-limits)
- [Private authentication](#private-authentication)
- [Roadmap](#roadmap)
- [Screenshots](#screenshots)
- [Development](#development)
- [Contributing](#contributing)
- [Disclaimer](#disclaimer)
- [Support](#support)
- [License](#license)

---

## Features

### Energy and fluid monitoring

- ⚡ Automatic EcoMeter and electrical circuit discovery
- 📊 Daily, weekly, monthly and yearly electricity consumption
- 💶 Electricity cost calculation
- 📈 Electricity consumption and cost projections
- 🔌 Per-circuit electricity and cost monitoring
- 💧 Cold and hot water consumption monitoring
- 🔥 Gas consumption monitoring
- 💶 Water and gas cost monitoring (when supported by Home + Control)

### Multiple homes and EcoMeters

Starting with v1.3.7, homes containing EcoMeters are discovered independently. Electricity contracts, measurements and retry caches are scoped to each home. Homes without an EcoMeter are ignored. If no usable electricity contract is available, energy measurements remain available while contract-based costs and tariff breakdowns are unavailable.

The bundled card v1.0.12 offers a meter selector when multiple EcoMeters are present in the same integration entry. Existing YAML configurations remain supported; selecting another meter uses automatically discovered sensors instead of explicit sensors belonging to the original meter. Separate cards can still be configured for each EcoMeter.

### Tariffs & contract

- 📋 Electricity contract information
- 🟢 Peak / Off-peak tariff detection
- 💲 Current electricity price
- ⏰ Next tariff change
- 📅 Weekly off-peak schedule and persistent contract change monitoring (1.4.0)
- 🔔 Optional [contract monitoring blueprint](docs/blueprints/contract-monitoring.md) for HA and mobile notifications

### Contract change notifications (1.4.0)

**English**

[![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fminimicro34%2Fha-legrand-energy%2Fblob%2Fmain%2Fdocs%2Fblueprints%2Fcontract_monitoring.yaml)

**Français**

[![Importer le blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fminimicro34%2Fha-legrand-energy%2Fblob%2Fmain%2Fdocs%2Fblueprints%2Fcontract_monitoring_fr.yaml)

Choose either language for the blueprint interface and notification messages. See the [English setup guide and FAQ](docs/blueprints/contract-monitoring.md) or the [guide et FAQ en français](docs/blueprints/contract-monitoring-fr.md) for setup, language switching and troubleshooting. The blueprint is optional and does not add API calls. Normal peak/off-peak transitions do not trigger contract-change notifications. The timetable is supplied by Home + Control, not independently read from Linky. The updated Diagnostics screenshot below shows the contract schedule tile and TIC status; the other card screenshots predate these additions.

<p align="center">
  <a href="docs/blueprints/contract-blueprint-en.png"><img src="docs/blueprints/contract-blueprint-en.png" alt="English contract monitoring blueprint editor" width="300"></a>
  <a href="docs/blueprints/contract-blueprint-fr.png"><img src="docs/blueprints/contract-blueprint-fr.png" alt="Blueprint français de surveillance du contrat" width="300"></a>
</p>

*English and French contract monitoring blueprints. Click to enlarge.*

### Home Assistant

- 🏠 Energy Dashboard compatible
- 🔄 Native Config Flow and reconfiguration
- 🔐 OAuth2 authentication and reauthentication
- 🩺 Diagnostics support
- 📦 HACS compatible

### TIC connectivity and Repairs (v1.3.9)

- Monitor the private Home + Control TIC (Télé-information client) link for each physical EcoMeter, at most once every five minutes per home.
- Automatically create a native Home Assistant Repair when a previously working link first reports a fresh disconnected state, and clear it after the first fresh connected reading.
- Do not interpret missing, stale or failed status responses as a confirmed disconnection or recovery. Installations that have never reported a connected TIC do not raise a TIC loss repair.
- Use the cached diagnostic binary sensor and card 1.0.12 to display the connection state and last check time. Dashboard rendering adds no cloud requests.

The maintainer validated both loss detection and automatic repair clearance on real hardware on December 13, 2026. If a repair appears, check the meter and Home + Control. Contact a qualified electrician if wiring requires attention.

### Reliability

- 🔄 Automatic OAuth token refresh
- 🔐 Automatic private session renewal
- 🛡️ Automatic recovery from temporary API errors
- 📉 Graceful handling of Netatmo API rate limits
- 🚀 Intelligent caching of historical measurements to reduce private API traffic
- 🛡️ Conservative suppression of probable catch-up interval-average power without altering recorded energy, costs or tariff allocation

## Known limitations

- Week, month, and year totals use the historical measurements available from Home + Control for the current calendar year.
- Historical totals before January 1 of the current year are not exposed as entities.
- Some advanced features rely on undocumented Netatmo web services and may be affected by future changes made by Netatmo.
- Changes to Netatmo private APIs may temporarily affect contract or tariff information.
- Water and gas cost entities depend on the information returned by Home + Control.
- Some installations expose consumption data but do not provide fluid pricing. In this case, the corresponding cost entities remain unavailable.
- Fluid measurements may remain unavailable when no consumption history exists in Home + Control.
- TIC status depends on undocumented private API fields and their freshness. A previously observed connection is required before raising a loss repair; after a restart without an existing repair, monitoring may need to observe a new connected state before detecting a loss.
- Catch-up protection requires sufficient aligned circuit evidence and a known contract. It may not detect every abnormal interval, especially when preceding measurements are missing or a calendar day changes. It does not repair or redistribute historical energy.
- Weekly off-peak schedules are supplied by Home + Control, not independently verified against Linky or the electricity supplier.
- Seasonal tariff schedules and future contract effective dates have not yet been validated. Custom contracts may require manual updates in Home + Control.
- Contract changes are detected during existing hourly refreshes and require a complete, changed contract response. Detection is not instantaneous, and cached information may remain visible if the response is incomplete or a refresh fails. A real supplier contract change and an uninterrupted tariff transition have not yet been independently verified on the maintainer's installation.
- The observed contract change time is not the supplier's confirmed effective date. Costs and tariff breakdowns across a change may be unavailable when native data is incomplete; recorded energy history is preserved.
- Contract change notifications require an optional blueprint. Mobile notifications may be retried or duplicated if acknowledgment fails, and intermediate changes may be missed while the automation is disabled. HACS updates do not automatically update imported blueprints; reimport them when their YAML changes.

---

## Supported devices

Currently tested with:

- ✅ Legrand EcoMeter
- ✅ Home + Control / Netatmo energy installations
- ✅ Electrical circuits discovered from the EcoMeter
- ✅ Cold water circuits exposed by the EcoMeter
- ✅ Hot water circuits exposed by the EcoMeter
- ✅ Gas circuits exposed by the EcoMeter

Support for additional Legrand energy devices may be added in future releases.

---

## Compatibility

| Component | Supported |
|-----------|-----------|
| Home Assistant | ✅ |
| HACS | ✅ |
| Home + Control | ✅ |
| Legrand EcoMeter | ✅ |
| Electricity | ✅ |
| Water | ✅ |
| Gas | ✅ |

### Home Assistant compatibility testing

The supported Home Assistant minimum is **2026.11.0**, validated by the fixed Minimum channel. Older versions may still work but are outside the current tested support policy. Automated compatibility checks run daily against available Home Assistant environments. See the [Home Assistant compatibility report](https://github.com/minimicro34/ha-legrand-energy/blob/compatibility-report/COMPATIBILITY.md) for tested commits, versions, results, test counts and coverage. Automated results do not replace real-hardware validation.

---

## Requirements

- Home Assistant 2026.11.0 or newer (supported minimum)
- A Legrand EcoMeter linked to a Netatmo / Legrand Home + Control account
- A Netatmo developer application with a Client ID and Client Secret

---

## Installation

### HACS (official catalog)

Legrand Energy is available in the **default HACS catalog**. You do not need to add a custom repository.

1. Open **HACS** in Home Assistant.
2. Search for **Legrand Energy** in the integration catalog.
3. Open **Legrand Energy** and select **Download**.
4. Restart Home Assistant.
5. Go to **Settings → Devices & services → Add integration**, search for **Legrand Energy**, and follow the configuration steps below.

---

## Configuration

Legrand Energy uses two separate authentication mechanisms:

- **Netatmo OAuth2** for the official public API
- **Netatmo / Home + Control account credentials** for private energy and contract data

### Netatmo developer application

Create a Netatmo developer application at:

https://dev.netatmo.com/apps/

Create a new application and obtain its:

- **Client ID**
- **Client Secret**

Leave the following fields empty:

- **Redirect URI**
- **Webhook URI**

No manual token generation is required.

### Application credentials

Legrand Energy uses Home Assistant's native **Application Credentials** support for the Netatmo OAuth2 Client ID and Client Secret.

In Home Assistant:

1. Go to **Settings → Devices & services**
2. Open the **⋮** menu
3. Select **Application credentials**
4. Add credentials for **Legrand Energy**
5. Enter the Client ID and Client Secret from your Netatmo developer application

When adding Legrand Energy, Home Assistant will use these credentials and guide you through the Netatmo OAuth2 authorization process.

OAuth access and refresh tokens are managed automatically by Home Assistant.

If the Netatmo OAuth authorization becomes invalid, Home Assistant will automatically start a reauthentication flow.

### Home + Control authentication

During initial setup, Legrand Energy also asks for the email address and password of your Netatmo / Legrand Home + Control account.

These credentials are used to establish the private authentication session required for data that is not available through the public API alone, including:

- Electricity contract
- Detailed energy measurements
- Peak / Off-peak tariff data
- Cost calculations
- Consumption projections
- Water and gas measurements when available

No browser extensions, cookie extraction, WebToken extraction or manual token management is required.

### Changing credentials

The two authentication mechanisms are managed separately.

To change your **Home + Control email address or password**:

1. Go to **Settings → Devices & services**
2. Open **Legrand Energy**
3. Select **Reconfigure**
4. Enter the new email address and password

Legrand Energy validates the new credentials, creates a new private authentication session and reloads the integration automatically.

The **Netatmo OAuth Client ID and Client Secret** are managed by Home Assistant under **Application credentials**, rather than through the Legrand Energy reconfiguration form.

---

## Bundled Lovelace card

The optional **Legrand Energy** card is shipped in this integration's release.
It does not require a second HACS repository.

1. Restart Home Assistant after installing or updating the integration.
2. For storage-managed dashboards, the integration **automatically registers**
   the JavaScript module resource `/legrand_energy/legrand-energy-card.js`.
   Check **Settings → Dashboards → Resources** before adding anything manually.
   If the resource is absent (for example with YAML-managed Lovelace
   resources), add that URL as a **JavaScript module** once.
3. Add a **Manual** card to a dashboard, using the entity IDs from your installation:

```yaml
type: custom:legrand-energy-card
title: Legrand Energy
entity: sensor.your_energy_today
power_entity: sensor.your_average_power
cost_entity: sensor.your_cost_today
tariff_entity: sensor.your_current_tariff
```

The `entity` field is required; the other fields are optional. The card
provides a summary (including interval-average power, not instantaneous power), period charts (**Day**, **Week**, **Month**, **Year**),
HP/HC breakdown from Home Assistant Recorder statistics, and collapsible
**Circuits** and **Diagnostics** sections. It does not create or modify
energy entities. Use your actual entity IDs, which depend on the discovered
installation.

The **Day** chart uses 30-minute bars when five-minute Recorder statistics
are available and falls back to hourly statistics otherwise. If Recorder
samples are missing, the corresponding energy is displayed in a separate
gray **N/R** (not allocated to a time slot) bar rather than assigned to an
arbitrary half-hour. The footer distinguishes allocated bars, N/R energy,
the current-day Legrand total, and the remaining difference.

The **Year** chart keeps all twelve calendar months visible. Months without
sufficient Recorder history are left blank, not shown as zero. The first
recorded month can be reconstructed from daily Recorder statistics when a
pre-month baseline and sufficient end-of-month evidence exist. Otherwise,
it remains blank rather than displaying an incomplete total. The ongoing
month is handled separately.

The chart uses Home Assistant's existing statistics; it does not import or
reconstruct historical measurements that Recorder never stored.

---

## Available entities

### Main EcoMeter

### Energy

- Energy today
- Peak energy today
- Off-peak energy today
- Energy this week
- Energy this month
- Energy this year

### Costs

- Cost today
- Peak cost today
- Off-peak cost today
- Cost this week
- Cost this month
- Cost this year

### Projections

- Projected energy today
- Projected energy this month
- Projected energy this year
- Projected cost today
- Projected cost this month
- Projected cost this year

### Contract

- Contract type
- Tariff option
- Subscribed power
- Peak price
- Off-peak price
- Current tariff
- Current electricity price
- Next tariff change

### Diagnostic connectivity

Each physical EcoMeter exposes a native TIC connectivity binary sensor with device class `connectivity` and entity category `diagnostic`. It exposes `tic_status` (`connected`, `disconnected`, `not_detected`, or `unknown`) and `last_checked` (the monitor check time, not the physical transition time). A binary sensor in the `off` state may mean either disconnected or not detected; the `tic_status` attribute distinguishes them.

### Individual circuits

Each electrical circuit exposes:

- Energy today
- Peak energy today
- Off-peak energy today
- Cost today
- Peak cost today
- Off-peak cost today

### Water circuits

Each cold or hot water circuit exposes:

- Consumption today
- Consumption this week
- Consumption this month
- Consumption this year

When Home + Control provides water pricing information, the following entities are also available:

- Cost today
- Cost this week
- Cost this month
- Cost this year

### Gas circuits

Each gas circuit exposes:

- Consumption today
- Consumption this week
- Consumption this month
- Consumption this year

When Home + Control provides gas pricing information, the following entities are also available:

- Cost today
- Cost this week
- Cost this month
- Cost this year

Home + Control reports gas consumption in dm³. Since 1 dm³ equals 1 litre, the integration exposes gas consumption in litres for Home Assistant compatibility.

---

## API rate limits

The Netatmo APIs may occasionally return temporary errors or rate-limit responses.

To improve reliability, historical measurements are cached in memory and refreshed only when necessary (startup, day change, or after a retry delay following a temporary failure). Current-day measurements automatically use a progressive retry backoff after temporary failures while continuing to expose the last successfully retrieved values.

The integration preserves the last successfully retrieved values while waiting for the private API to recover, avoiding unnecessary entity unavailability and significantly reducing unnecessary calls to the Netatmo private endpoints.

Average power retains the original measurement timestamp and is marked old after 30 minutes. Valid interval averages can remain available for up to 90 minutes to accommodate delayed publication; older readings become unavailable. This is not instantaneous power.

Starting with v1.3.9, probable catch-up readings are excluded from published interval-average power when a whole-home interval exceeds both 20 kW and three times the known contract power, immediately after two contiguous zero-total intervals with at least 100 Wh of aligned circuit consumption in each. The affected average power is unavailable until a newer valid measurement arrives. Native energy totals, costs, HP/HC allocation and cached history remain unchanged; no artificial historical redistribution is performed.

TIC monitoring adds at most 12 private status calls per hour per home containing an EcoMeter. Temporary status errors retry after 15 minutes; a status rate-limit response pauses monitoring across homes for one hour. This does not change the existing measurement polling schedule. The public/private quota relationship is not established.

Electricity contract information is cached for one hour. If a private API request fails (including HTTP 5xx or network errors), the integration retains the last valid contract and retries after 5, 15, 30, then 60 minutes (capped at 60 minutes). A successful refresh restores the normal hourly schedule. Authentication and rate-limit errors continue to use their existing handling.

---

## Private authentication

Legrand Energy automatically manages the private Netatmo / Home + Control authentication session.

The integration stores the authentication data in the Home Assistant config entry and automatically renews the private session when required.

No manual renewal of cookies, WebTokens or other private authentication values is required.

If your Home + Control account credentials change, use the integration's **Reconfigure** action to authenticate again.

---

## Roadmap

- Support for additional Legrand energy devices
- Additional diagnostics
- Fluid consumption projections

---

## Screenshots

The bundled **Legrand Energy Lovelace card (v1.0.12)** includes Day, Week, Month, and Year views, plus expandable Circuits and Diagnostics panels.

The charts prefer cached **Home + Control interval history**, including native HP/HC measurements. Home Assistant Recorder is used as a fallback when native history is temporarily unavailable. At midnight, the Day chart waits for the first new-day measurements rather than displaying yesterday's consumption.

The six screenshots below illustrate the bundled Lovelace card with native Home + Control measurements. The Diagnostics screenshot uses card v1.0.12; the other five are from an earlier card version.

### Day

![Legrand Energy — Day chart](docs/card-day.png)

*30-minute energy intervals with HP/HC breakdown and estimated cost tooltips. *

### Week

![Legrand Energy — Week chart](docs/card-week.png)

*Daily electricity consumption over the current week.*

### Month

![Legrand Energy — Month chart](docs/card-month.png)

*Daily electricity consumption over the current month.*

### Year

![Legrand Energy — Year chart](docs/card-year.png)

*Monthly electricity consumption, preserving gaps where no reliable history exists.*

### Circuits

![Legrand Energy — Circuits panel](docs/card-circuits.png)

*Expanded circuit breakdown, including the estimated average power for “Reste de la maison” when synchronized measurements are available.*

### Diagnostics

Card 1.0.12 displays the selected EcoMeter's cached TIC link status and last check time, with theme-aware green (connected), red (disconnected), neutral (not detected) and amber (unknown) status text. The native diagnostic binary sensor exposes `tic_status` (connected, disconnected, not_detected, unknown) and `last_checked`. It makes no additional cloud requests. A previously observed connected link is required before a repair can be raised; a never-observed connection is not treated as a fault.


![Legrand Energy — Diagnostics panel](docs/card-diagnostics.png)

*Expanded diagnostics, contract monitoring and TIC status (card v1.0.12).*

---

## Development

Development instructions and contribution guidelines are available in [CONTRIBUTING.md](CONTRIBUTING.md).

Common commands:

```bash
make compile
make format
make format-check
make lint
make typecheck
make test
make check
make clean
```

`make check` runs the complete local validation pipeline
(compile, formatting, linting, type checking and tests),
matching the GitHub CI workflow.

Signed releases additionally require HACS and Hassfest validation. Release notes report the Python and JavaScript test results and coverage from artifacts generated by the release workflow, before the tested commit is published with a verified GPG-signed tag.

---

## Contributing

Contributions are welcome.

Please read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting changes.

Please open an Issue before submitting a Pull Request for significant changes.

⚠️ **Never publish authentication credentials, cookies, access tokens, refresh tokens, or private API secrets.**

---

## Disclaimer

This project is **not affiliated with, endorsed by, or supported by Legrand or Netatmo**.

It uses official public APIs together with undocumented endpoints required to provide additional energy features. Those undocumented endpoints may change without notice.

---

## Support

If you find Legrand Energy useful and would like to support its development, you can buy me a coffee.

<p align="center">
  <a href="https://buymeacoffee.com/minimicro34">
    <img
      src="https://github.com/appcraftstudio/buymeacoffee/raw/master/Images/snapshot-bmc-button.png"
      alt="Buy Me a Coffee"
      width="300"
    />
  </a>
</p>

Your support helps me dedicate more time to improving the integration, adding new features and fixing issues.

Bug reports, feature suggestions, contributions and GitHub stars are also greatly appreciated.

Please use GitHub Issues for bug reports and feature requests.

When reporting an issue, always attach diagnostics generated by Home Assistant whenever possible.

Please include the integration version, Home Assistant version and diagnostics whenever possible.

## License

Copyright (c) 2026 minimicro34

This project is licensed under the [GNU General Public License v3.0 or later](LICENSE).
