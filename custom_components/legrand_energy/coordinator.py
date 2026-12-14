"""Data update coordinator for Legrand Energy."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .api import (
    LegrandEnergyApi,
    LegrandEnergyApiError,
    LegrandEnergyAuthenticationError,
)
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .contract_monitor import ContractMonitor
from .contract_service import ContractService
from .helpers.measurement_diagnostics import numeric_row, status_structure, tic_status
from .helpers.measurement_processor import MeasurementProcessor
from .measurement_service import MeasurementService
from .models import (
    FluidMeasurements,
    LegrandEnergyData,
    LegrandMeasurements,
    LegrandModule,
    LegrandProjections,
)
from .models.contract import Contract
from .module_service import ModuleService
from .private_api import (
    LegrandPrivateApi,
    LegrandPrivateApiAuthenticationError,
    LegrandPrivateApiError,
    LegrandPrivateApiRateLimitError,
)
from .tariff_engine import TariffEngine, TariffState
from .tic_monitor import TicMonitor, TicReading

_LOGGER = logging.getLogger(__name__)


class LegrandEnergyCoordinator(DataUpdateCoordinator[LegrandEnergyData]):
    """Coordinate Legrand Energy API updates."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        api: LegrandEnergyApi,
        private_api: LegrandPrivateApi | None = None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            logger=_LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
        )

        self.api = api
        self.private_api = private_api
        self._module_service = ModuleService(api)

        self._contract_service = (
            ContractService(private_api) if private_api is not None else None
        )
        self._measurement_service = (
            MeasurementService(private_api) if private_api is not None else None
        )

        self._home_services: dict[str, tuple[ContractService, MeasurementService]] = {}
        self._tic_monitor: TicMonitor | None = None
        self._contract_monitor = ContractMonitor(hass, config_entry.entry_id)

    def enable_tic_monitor(self) -> None:
        """Enable TIC monitoring after successful initial setup."""
        if self.private_api is not None:
            self._tic_monitor = TicMonitor(
                self.hass, self.config_entry.entry_id, self.private_api
            )

    def tic_reading(self, module: LegrandModule | None) -> TicReading:
        """Expose cached TIC diagnostics for the selected physical meter."""
        if self._tic_monitor is not None and module is not None:
            home_id = module.home_id or self.api.get_first_home_id()
            if home_id is not None:
                return self._tic_monitor.reading(home_id, module.id)
        return TicReading("unknown", None)

    def contract_reading(self, module: LegrandModule | None) -> dict[str, Any] | None:
        """Return the monitored contract and cache status for the selected home."""
        if module is None:
            return None
        home_id = module.home_id or self.api.get_first_home_id()
        if home_id is None:
            return None
        record = self._contract_monitor.reading(home_id)
        services = self._home_services.get(home_id)
        service = services[0] if services else self._contract_service
        if record is None or service is None:
            return None
        return {
            **record,
            "last_checked": service.last_checked,
            "response_status": service.response_status,
            "observed_fields": list(service.contract_fields),
        }

    async def _async_get_contract(
        self,
        home_id: str,
        service: ContractService,
        measurements: MeasurementService,
    ) -> Contract | None:
        """Restore the contract and history boundary before the existing refresh."""
        cached = await self._contract_monitor.async_restore(home_id)
        service.restore_cached_contract(cached)
        measurements.contract_boundary = self._contract_monitor.boundary(home_id)
        contract = await service.async_get(home_id)
        if service.fresh:
            await self._contract_monitor.async_observe(home_id, contract)
            measurements.contract_boundary = self._contract_monitor.boundary(home_id)
        return contract

    def _services_for_home(
        self, home_id: str
    ) -> tuple[ContractService, MeasurementService]:
        """Keep private caches and backoffs isolated by home."""
        if home_id not in self._home_services:
            assert self.private_api is not None
            self._home_services[home_id] = (
                ContractService(self.private_api),
                MeasurementService(self.private_api),
            )
        return self._home_services[home_id]

    async def async_debug_homestatus(self) -> None:
        """Inspect TIC status using only the private Home + Control session."""
        if self.private_api is None:
            _LOGGER.warning("Private Home + Control API is unavailable")
            return

        home_ids = list(self.data.homes) if self.data else []
        if not home_ids:
            legacy_home_id = self.api.get_first_home_id()
            if legacy_home_id is not None:
                home_ids.append(legacy_home_id)
        if not home_ids:
            _LOGGER.warning("Unable to probe Home + Control status: no home found")
            return

        for index, home_id in enumerate(sorted(home_ids), start=1):
            try:
                payload = await self.private_api.homestatus(home_id)
            except LegrandPrivateApiError as err:
                _LOGGER.warning(
                    "Legrand homestatus private probe failed: home=%d error=%s",
                    index,
                    type(err).__name__,
                )
            else:
                self._log_home_status(payload, home_id, index)

    @staticmethod
    def _log_home_status(
        payload: dict[str, Any], home_id: str, home_index: int
    ) -> None:
        """Log bounded diagnostic fields without disclosing home identifiers."""
        body = payload.get("body")
        home = body.get("home") if isinstance(body, dict) else None
        if isinstance(home, dict) and home.get("id") not in (None, home_id):
            _LOGGER.warning(
                "Legrand homestatus response home mismatch: source=private home=%d",
                home_index,
            )
            return
        _LOGGER.warning(
            "Legrand Energy homestatus structure: source=private home=%d fields=%s",
            home_index,
            status_structure(payload),
        )
        _LOGGER.warning(
            "Legrand Energy TIC probe: source=private home=%d meters=%s",
            home_index,
            tic_status(payload),
        )

    async def async_debug_history(self, start: datetime, end: datetime) -> None:
        """Probe one unambiguous meter without modifying measurement caches."""
        if self.private_api is None or self.data is None:
            raise ValueError("Private measurement API unavailable")
        if not timedelta(0) < end - start <= timedelta(days=1):
            raise ValueError("Diagnostic window must be at most one day")
        totals = [
            module
            for module in self.data.modules.values()
            if module.bridge is not None and module.id.endswith("#5")
        ]
        if len(totals) != 1:
            raise ValueError("Diagnostic requires exactly one EcoMeter")
        total = totals[0]
        home_id = total.home_id or self.api.get_first_home_id()
        if home_id is None:
            raise ValueError("Diagnostic home unavailable")
        modules = [
            (module.id, module.bridge)
            for module in self.data.modules.values()
            if module.bridge is not None
            and module.bridge == total.bridge
            and module.home_id == total.home_id
            and module.id.rsplit("#", 1)[-1] in {"0", "1", "2", "3", "4", "5"}
        ]
        payload = await self.private_api.get_electricity_measures(
            home_id, modules, int(start.timestamp()), int(end.timestamp())
        )
        aliases = {module_id: module_id.rsplit("#", 1)[-1] for module_id, _ in modules}
        for item in payload.get("body", {}).get("home", {}).get("modules", []):
            alias = aliases.get(item.get("id"))
            if alias is None:
                continue
            for measure in item.get("measures", []):
                begin = measure.get("beg_time")
                step = measure.get("step_time")
                if not isinstance(begin, int) or not isinstance(step, int):
                    continue
                rows = [numeric_row(row) for row in measure.get("value", [])]
                _LOGGER.warning(
                    "Legrand history probe: circuit=%s begin=%d step=%d rows=%s",
                    alias,
                    begin,
                    step,
                    rows,
                )

    async def async_debug_tariff_fields(self) -> None:
        """Log current and midnight-adjacent tariff state at INFO level."""
        if self.data and self.data.homes:
            for index, home in enumerate(self.data.homes.values(), start=1):
                _LOGGER.info("Legrand tariff diagnostic: home=%d", index)
                self._debug_contract(home.contract)
        else:
            self._debug_contract(self.data.contract if self.data else None)

    @staticmethod
    def _debug_contract(contract: Contract | None) -> None:
        """Inspect the tariff of one home."""
        now = dt_util.now()
        if contract is None:
            _LOGGER.info(
                "Legrand tariff fields diagnostic: time=%s contract=unavailable",
                now.isoformat(),
            )
            return

        engine = TariffEngine(contract)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        samples = (
            ("previous_day_2359", midnight - timedelta(minutes=1)),
            ("today_0000", midnight),
            ("today_0005", midnight + timedelta(minutes=5)),
            ("now", now),
            ("next_day_0000", midnight + timedelta(days=1)),
        )
        _LOGGER.info(
            "Legrand tariff fields diagnostic: time=%s option=%s "
            "tariff=%s zones=%s timetable=%s",
            now.isoformat(),
            contract.tariff_option,
            contract.tariff,
            [(z.id, z.price_type, z.price) for z in contract.zones],
            [(p.zone_id, p.minute_offset) for p in contract.timetable],
        )
        for label, instant in samples:
            try:
                state = engine.state_at(instant)
                _LOGGER.info(
                    "Legrand tariff fields diagnostic: sample=%s time=%s "
                    "zone_id=%s zone=%s off_peak=%s price=%s next_change=%s",
                    label,
                    instant.isoformat(),
                    state.zone_id,
                    state.zone_name,
                    state.is_off_peak,
                    state.price,
                    state.next_change.isoformat() if state.next_change else None,
                )
            except ValueError as err:
                _LOGGER.info(
                    "Legrand tariff fields diagnostic: sample=%s time=%s error=%s",
                    label,
                    instant.isoformat(),
                    err,
                )

    async def async_debug_native_price_fields(self) -> None:
        """Inspect raw Netatmo price series without changing sensor values."""
        if self.private_api is None or self.data is None:
            _LOGGER.info(
                "Legrand native price diagnostic: private API/data unavailable"
            )
            return

        if self.data.homes:
            for index, (home_id, home_data) in enumerate(
                sorted(self.data.homes.items()), start=1
            ):
                _LOGGER.info("Legrand native price diagnostic: home=%d", index)
                await self._async_debug_home_prices(home_id, home_data.modules)
            return
        await self._async_debug_home_prices(
            self.api.get_first_home_id(), self.data.modules
        )

    async def _async_debug_home_prices(
        self, home_id: str | None, home_modules: dict[str, LegrandModule]
    ) -> None:
        """Inspect native price fields in the matching home."""
        assert self.private_api is not None
        module = MeasurementProcessor.find_total_module(home_modules)
        if home_id is None or module is None:
            _LOGGER.info(
                "Legrand native price diagnostic: home/total module unavailable"
            )
            return

        now = dt_util.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        fields = (
            "sum_energy_elec,sum_energy_elec$0,sum_energy_elec$1,"
            "sum_energy_elec$2,sum_energy_price$0,sum_energy_price$1,"
            "sum_energy_price$2"
        )
        home: dict[str, Any] = {
            "id": home_id,
            "modules": [{"id": module.id, "type": fields}],
            "rooms": [],
        }
        if module.bridge is not None:
            home["modules"][0]["bridge"] = module.bridge

        try:
            payload = await self.private_api.get_home_measure(
                home=home,
                scale="5min",
                real_time=True,
                date_begin=int((midnight - timedelta(days=1)).timestamp()),
                date_end=int(now.timestamp()),
            )
        except Exception as err:
            _LOGGER.warning(
                "Legrand native price diagnostic: gethomemeasure failed (%s)",
                type(err).__name__,
            )
            return

        body = payload.get("body")
        home_data = body.get("home") if isinstance(body, dict) else None
        modules = home_data.get("modules") if isinstance(home_data, dict) else None
        _LOGGER.info(
            "Legrand native price diagnostic: requested_fields=%s response_modules=%s",
            fields,
            len(modules) if isinstance(modules, list) else "missing",
        )
        if not isinstance(modules, list):
            return

        field_names = fields.split(",")
        daily_totals: dict[str, dict[str, float]] = {}
        daily_counts: dict[str, dict[str, int]] = {}
        for item in modules:
            if not isinstance(item, dict) or item.get("id") != module.id:
                continue
            measures = item.get("measures")
            if not isinstance(measures, list):
                _LOGGER.info("Legrand native price diagnostic: measures=missing")
                continue
            for measure in measures:
                if not isinstance(measure, dict):
                    continue
                start = measure.get("beg_time")
                step = measure.get("step_time")
                rows = measure.get("value")
                if (
                    not isinstance(start, int)
                    or not isinstance(step, int)
                    or not isinstance(rows, list)
                ):
                    _LOGGER.info(
                        "Legrand native price diagnostic: invalid measure structure"
                    )
                    continue
                _LOGGER.info(
                    "Legrand native price diagnostic: beg_time=%s step_time=%s rows=%d",
                    start,
                    step,
                    len(rows),
                )
                by_day: dict[
                    str,
                    list[tuple[str, dict[str, Any], dict[str, Any]]],
                ] = {}
                for index, row in enumerate(rows):
                    if not isinstance(row, list):
                        continue
                    stamp = datetime.fromtimestamp(start + index * step, UTC)
                    local = dt_util.as_local(stamp)
                    day = local.date().isoformat()
                    prices = {
                        field_names[pos]: row[pos] if pos < len(row) else None
                        for pos in (4, 5, 6)
                    }
                    energies = {
                        field_names[pos]: row[pos] if pos < len(row) else None
                        for pos in (1, 2, 3)
                    }
                    if any(value is not None for value in prices.values()):
                        by_day.setdefault(day, []).append(
                            (local.isoformat(), prices, energies)
                        )
                    totals = daily_totals.setdefault(
                        day, {"hp_wh": 0.0, "hc_wh": 0.0, "hp_eur": 0.0, "hc_eur": 0.0}
                    )
                    counts = daily_counts.setdefault(day, {"hp": 0, "hc": 0, "rows": 0})
                    counts["rows"] += 1
                    for suffix, label in (("1", "hp"), ("2", "hc")):
                        energy = energies[f"sum_energy_elec${suffix}"]
                        price = prices[f"sum_energy_price${suffix}"]
                        if (
                            isinstance(energy, (int, float))
                            and not isinstance(energy, bool)
                            and isinstance(price, (int, float))
                            and not isinstance(price, bool)
                        ):
                            totals[f"{label}_wh"] += energy
                            totals[f"{label}_eur"] += price
                            counts[label] += 1
                for day, samples in sorted(by_day.items()):
                    _LOGGER.info(
                        (
                            "Legrand native price diagnostic: day=%s nonempty_rows=%d "
                            "first=%s last=%s"
                        ),
                        day,
                        len(samples),
                        samples[0],
                        samples[-1],
                    )
                if not by_day:
                    _LOGGER.info(
                        (
                            "Legrand native price diagnostic: no non-null price values "
                            "in %d rows"
                        ),
                        len(rows),
                    )

        for day, totals in sorted(daily_totals.items()):
            counts = daily_counts[day]
            hp_kwh = totals["hp_wh"] / 1000
            hc_kwh = totals["hc_wh"] / 1000
            _LOGGER.info(
                (
                    "Legrand native price diagnostic: daily_total day=%s "
                    "hp_kwh=%.4f hc_kwh=%.4f total_kwh=%.4f "
                    "hp_eur=%.4f hc_eur=%.4f total_eur=%.4f "
                    "hp_intervals=%d hc_intervals=%d rows=%d"
                ),
                day,
                hp_kwh,
                hc_kwh,
                hp_kwh + hc_kwh,
                totals["hp_eur"],
                totals["hc_eur"],
                totals["hp_eur"] + totals["hc_eur"],
                counts["hp"],
                counts["hc"],
                counts["rows"],
            )

    def cached_energy_history(
        self, *, start: datetime, end: datetime, module_id: str | None = None
    ) -> list[dict[str, object]]:
        """Return cached history for the selected EcoMeter only."""
        data: LegrandEnergyData | None = getattr(self, "data", None)
        if data is None:
            return []
        modules = data.modules
        if module_id is not None:
            anchor = modules.get(module_id)
            if anchor is None:
                return []
            parent = anchor.bridge or anchor.id
            modules = {
                key: value
                for key, value in modules.items()
                if value.id == parent or value.bridge == parent
            }
        elif len(data.homes) > 1:
            return []
        total = MeasurementProcessor.find_total_module(modules)
        if total is None:
            return []
        service = self._measurement_service
        if total.home_id is not None:
            services = self._home_services.get(total.home_id)
            service = services[1] if services else None
        if service is None:
            return []
        return service.cached_energy_history(total.id, start=start, end=end)

    async def _async_update_data(self) -> LegrandEnergyData:
        """Fetch and assemble the latest Legrand Energy data."""
        try:
            modules = await self._module_service.async_get()

            grouped: dict[str, dict[str, LegrandModule]] = {}
            for module_id, module in modules.items():
                if module.home_id is not None:
                    grouped.setdefault(module.home_id, {})[module_id] = module

            if grouped:
                homes: dict[str, LegrandEnergyData] = {}
                for home_id, home_modules in sorted(grouped.items()):
                    if self.private_api is None:
                        homes[home_id] = LegrandEnergyData(modules=home_modules)
                        continue
                    contract_service, measurement_service = self._services_for_home(
                        home_id
                    )
                    previous = self.data.homes.get(home_id) if self.data else None
                    homes[home_id] = await self._async_home_data(
                        home_id,
                        home_modules,
                        contract_service,
                        measurement_service,
                        previous,
                    )
                if self._tic_monitor is not None:
                    for home_id, home_modules in sorted(grouped.items()):
                        await self._tic_monitor.async_poll(home_id, home_modules)
                self._home_services = {
                    key: value
                    for key, value in self._home_services.items()
                    if key in grouped
                }
                primary = next(iter(homes.values()))
                return LegrandEnergyData(
                    modules=modules,
                    contract=primary.contract if len(homes) == 1 else None,
                    tariff=primary.tariff if len(homes) == 1 else None,
                    measurements=primary.measurements if len(homes) == 1 else None,
                    projections=primary.projections if len(homes) == 1 else None,
                    measurements_by_module={
                        key: value
                        for home in homes.values()
                        for key, value in home.measurements_by_module.items()
                    },
                    water_measurements_by_module={
                        key: value
                        for home in homes.values()
                        for key, value in home.water_measurements_by_module.items()
                    },
                    gas_measurements_by_module={
                        key: value
                        for home in homes.values()
                        for key, value in home.gas_measurements_by_module.items()
                    },
                    homes=homes,
                )

            contract: Contract | None = None
            tariff: TariffState | None = None
            measurements: LegrandMeasurements | None = None
            measurements_by_module: dict[str, LegrandMeasurements] = {}
            water_measurements_by_module: dict[str, FluidMeasurements] = {}
            gas_measurements_by_module: dict[str, FluidMeasurements] = {}
            projections: LegrandProjections | None = None

            legacy_home_id = self.api.get_first_home_id()

            if (
                self._contract_service is not None
                and self._measurement_service is not None
                and legacy_home_id is not None
            ):
                contract = await self._async_get_contract(
                    legacy_home_id,
                    self._contract_service,
                    self._measurement_service,
                )
                tariff_engine = TariffEngine(contract) if contract is not None else None

                if tariff_engine is not None:
                    try:
                        tariff = tariff_engine.current_state(dt_util.now())
                    except ValueError as err:
                        _LOGGER.warning(
                            "Unable to determine current tariff: %s",
                            err,
                        )

                (
                    measurements,
                    measurements_by_module,
                    water_measurements_by_module,
                    gas_measurements_by_module,
                    projections,
                ) = await self._measurement_service.async_get_all(
                    home_id=legacy_home_id,
                    modules=modules,
                    contract=contract,
                    tariff_engine=tariff_engine,
                    previous_data=self.data,
                )
                if self._tic_monitor is not None:
                    await self._tic_monitor.async_poll(legacy_home_id, modules)

            return LegrandEnergyData(
                modules=modules,
                contract=contract,
                tariff=tariff,
                measurements=measurements,
                measurements_by_module=measurements_by_module,
                water_measurements_by_module=water_measurements_by_module,
                gas_measurements_by_module=gas_measurements_by_module,
                projections=projections,
            )

        except LegrandPrivateApiRateLimitError as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Netatmo API rate limit reached, keeping previous values",
                )
                return self.data

            raise UpdateFailed("Netatmo API rate limit exceeded") from err

        except LegrandPrivateApiAuthenticationError as err:
            if self.data is not None:
                reason = str(err).removeprefix(
                    "Unable to refresh private Netatmo authentication: "
                )
                if reason == "Netatmo checklogin did not return a new access token":
                    reason = "checklogin: no access token"
                interval = self.update_interval or DEFAULT_SCAN_INTERVAL
                _LOGGER.warning(
                    "Private Netatmo authentication failed (%s); "
                    "keeping cached data, next scheduled update in ~%ss",
                    reason,
                    int(interval.total_seconds()),
                )
                return self.data

            raise UpdateFailed(f"Private Netatmo authentication failed: {err}") from err

        except LegrandEnergyAuthenticationError as err:
            raise ConfigEntryAuthFailed("Netatmo OAuth authentication expired") from err

        except LegrandEnergyApiError as err:
            raise UpdateFailed(f"Unable to update Legrand Energy data: {err}") from err

    async def _async_home_data(
        self,
        home_id: str,
        modules: dict[str, LegrandModule],
        contract_service: ContractService,
        measurement_service: MeasurementService,
        previous: LegrandEnergyData | None,
    ) -> LegrandEnergyData:
        """Fetch data for exactly one home."""
        contract = await self._async_get_contract(
            home_id, contract_service, measurement_service
        )
        engine = TariffEngine(contract) if contract is not None else None
        tariff = None
        if engine is not None:
            try:
                tariff = engine.current_state(dt_util.now())
            except ValueError as err:
                _LOGGER.warning("Unable to determine current tariff: %s", err)
                engine = None
        (
            measurements,
            electricity,
            water,
            gas,
            projections,
        ) = await measurement_service.async_get_all(
            home_id=home_id,
            modules=modules,
            contract=contract,
            tariff_engine=engine,
            previous_data=previous,
        )
        return LegrandEnergyData(
            modules=modules,
            contract=contract,
            tariff=tariff,
            measurements=measurements,
            measurements_by_module=electricity,
            water_measurements_by_module=water,
            gas_measurements_by_module=gas,
            projections=projections,
        )
