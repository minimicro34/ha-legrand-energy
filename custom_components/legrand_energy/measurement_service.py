"""Electricity and fluid measurement orchestration service."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import date, datetime, timedelta

from homeassistant.util import dt as dt_util

from .helpers.catch_up import catch_up_timestamp
from .helpers.energy_series import EnergyPoint
from .helpers.fluid_measurement_processor import FluidMeasurementProcessor
from .helpers.measurement_processor import (
    MAX_AVERAGE_POWER_AGE_SECONDS,
    MeasurementProcessor,
)
from .helpers.private_measure_decoder import decode_points_by_module
from .helpers.retry_backoff import RetryBackoff
from .models import (
    FluidMeasurements,
    LegrandEnergyData,
    LegrandMeasurements,
    LegrandModule,
    LegrandProjections,
)
from .models.contract import Contract
from .models.fluid import FluidType
from .private_api import (
    LegrandPrivateApi,
    LegrandPrivateApiAuthenticationError,
    LegrandPrivateApiError,
    LegrandPrivateApiRateLimitError,
)
from .tariff_engine import TariffEngine

_LOGGER = logging.getLogger(__name__)

HISTORICAL_RETRY_DELAYS = (timedelta(minutes=15),)

CURRENT_DAY_RETRY_DELAYS = (
    timedelta(minutes=2),
    timedelta(minutes=5),
    timedelta(minutes=10),
    timedelta(minutes=15),
)


class MeasurementService:
    """Fetch and process electricity and fluid measurements."""

    def __init__(self, private_api: LegrandPrivateApi) -> None:
        """Initialize the measurement service."""
        self._private_api = private_api

        self.contract_boundary: datetime | None = None
        self._historical_points_by_module: dict[str, list[EnergyPoint]] = {}
        self._historical_cache_date: date | None = None
        self._today_points_by_module: dict[str, list[EnergyPoint]] = {}
        self._today_cache_date: date | None = None
        self._historical_backoff = RetryBackoff(HISTORICAL_RETRY_DELAYS)

        self._current_day_backoff = RetryBackoff(CURRENT_DAY_RETRY_DELAYS)
        self._waiting_today_points: set[str] = set()
        self._suppressed_average: dict[str, datetime] = {}

    def _modules_for_fluid(
        self,
        modules: list[LegrandModule],
        fluid_type: FluidType,
    ) -> list[tuple[str, str]]:
        """Return module payload for a specific fluid type."""
        return [
            (module.id, module.bridge)
            for module in modules
            if module.bridge is not None and module.fluid_type is fluid_type
        ]

    async def _fetch_points_by_module(
        self,
        *,
        home_id: str,
        modules: list[tuple[str, str]],
        fluid_type: FluidType,
        date_begin: int,
        date_end: int,
        scale: str,
    ) -> dict[str, list[EnergyPoint]]:
        """Fetch and decode measurements for one fluid type."""
        if not modules:
            return {}

        raw = await self._private_api.get_fluid_measures(
            home_id=home_id,
            modules=modules,
            fluid_type=fluid_type,
            date_begin=date_begin,
            date_end=date_end,
            scale=scale,
        )

        points_by_module = decode_points_by_module(
            raw,
            fluid_type=fluid_type,
        )

        if scale == "5min" and fluid_type is FluidType.ELECTRICITY:
            body = raw.get("body")
            home = body.get("home") if isinstance(body, dict) else None
            raw_modules = home.get("modules") if isinstance(home, dict) else None
            raw_counts: list[tuple[int, int]] = []
            if isinstance(raw_modules, list):
                for item in raw_modules:
                    if not isinstance(item, dict):
                        continue
                    measures = item.get("measures")
                    if not isinstance(measures, list):
                        raw_counts.append((0, 0))
                        continue
                    rows = sum(
                        len(measure.get("value", []))
                        for measure in measures
                        if isinstance(measure, dict)
                        and isinstance(measure.get("value"), list)
                    )
                    raw_counts.append((len(measures), rows))
            decoded_counts = [len(points) for points in points_by_module.values()]
            timestamps = [
                point.timestamp
                for points in points_by_module.values()
                for point in points
            ]
            _LOGGER.debug(
                "Current-day API diagnostic: requested_modules=%d "
                "response_modules=%s raw_measures=%s raw_rows=%s "
                "decoded_points=%s first=%s last=%s "
                "range_start=%s range_end=%s",
                len(modules),
                len(raw_modules) if isinstance(raw_modules, list) else "missing",
                sum(item[0] for item in raw_counts),
                sum(item[1] for item in raw_counts),
                sum(decoded_counts),
                min(timestamps).isoformat() if timestamps else "none",
                max(timestamps).isoformat() if timestamps else "none",
                date_begin,
                date_end,
            )

        for module_id, _bridge in modules:
            points_by_module.setdefault(module_id, [])

        return points_by_module

    async def async_get_all(
        self,
        *,
        home_id: str,
        modules: dict[str, LegrandModule],
        contract: Contract | None,
        tariff_engine: TariffEngine | None,
        previous_data: LegrandEnergyData | None,
    ) -> tuple[
        LegrandMeasurements | None,
        dict[str, LegrandMeasurements],
        dict[str, FluidMeasurements],
        dict[str, FluidMeasurements],
        LegrandProjections | None,
    ]:
        """Fetch and calculate measurements for every supported module."""
        circuits = [module for module in modules.values() if module.bridge is not None]

        if not circuits:
            return None, {}, {}, {}, None

        now = dt_util.now()

        today_start = now.replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )
        week_start = today_start - timedelta(days=today_start.weekday())
        month_start = today_start.replace(day=1)
        year_start = today_start.replace(
            month=1,
            day=1,
        )

        electricity_modules = self._modules_for_fluid(
            circuits,
            FluidType.ELECTRICITY,
        )
        water_modules = self._modules_for_fluid(
            circuits,
            FluidType.WATER,
        )
        gas_modules = self._modules_for_fluid(
            circuits,
            FluidType.GAS,
        )

        fluid_module_groups = (
            (FluidType.ELECTRICITY, electricity_modules),
            (FluidType.WATER, water_modules),
            (FluidType.GAS, gas_modules),
        )

        if not any(fluid_modules for _fluid_type, fluid_modules in fluid_module_groups):
            return None, {}, {}, {}, None

        history_is_outdated = self._historical_cache_date != today_start.date()

        if history_is_outdated and self._historical_backoff.is_ready(now):
            try:
                historical_points_by_module: dict[str, list[EnergyPoint]] = {}

                if year_start < today_start:
                    for fluid_type, fluid_modules in fluid_module_groups:
                        historical_points_by_module.update(
                            await self._fetch_points_by_module(
                                home_id=home_id,
                                modules=fluid_modules,
                                fluid_type=fluid_type,
                                date_begin=int(year_start.timestamp()),
                                date_end=int(today_start.timestamp()) - 1,
                                scale="1day",
                            )
                        )

            except (
                LegrandPrivateApiAuthenticationError,
                LegrandPrivateApiRateLimitError,
            ):
                raise

            except LegrandPrivateApiError as err:
                retry_delay = self._historical_backoff.record_failure(now)

                _LOGGER.warning(
                    "Unable to update historical private measurements, "
                    "keeping cached data and retrying in %s: %s",
                    retry_delay,
                    err,
                )

            else:
                self._historical_points_by_module = historical_points_by_module
                self._historical_cache_date = today_start.date()

                previous_failure_count = self._historical_backoff.reset()

                if previous_failure_count:
                    _LOGGER.info(
                        "Historical private measurements recovered "
                        "after %s failed update(s)",
                        previous_failure_count,
                    )

        if not self._current_day_backoff.is_ready(now):
            return self._cached_result(previous_data)

        try:
            today_points_by_module: dict[str, list[EnergyPoint]] = {}

            for fluid_type, fluid_modules in fluid_module_groups:
                today_points_by_module.update(
                    await self._fetch_points_by_module(
                        home_id=home_id,
                        modules=fluid_modules,
                        fluid_type=fluid_type,
                        date_begin=int(today_start.timestamp()),
                        date_end=int(now.timestamp()),
                        scale="5min",
                    )
                )

        except (
            LegrandPrivateApiAuthenticationError,
            LegrandPrivateApiRateLimitError,
        ):
            raise

        except LegrandPrivateApiError as err:
            retry_delay = self._current_day_backoff.record_failure(now)

            _LOGGER.warning(
                "Unable to update current-day private measurements, "
                "keeping cached data and retrying in %s: %s",
                retry_delay,
                err,
            )

            return self._cached_result(previous_data)

        previous_failure_count = self._current_day_backoff.reset()

        if previous_failure_count:
            _LOGGER.info(
                "Current-day private measurements recovered after %s failed update(s)",
                previous_failure_count,
            )

        self._today_points_by_module = today_points_by_module
        self._today_cache_date = today_start.date()
        historical_points = self._historical_points_by_module

        points_by_module = {
            module_id: sorted(
                historical_points.get(module_id, [])
                + today_points_by_module.get(module_id, []),
                key=lambda point: point.timestamp,
            )
            for module_id in historical_points.keys() | today_points_by_module.keys()
        }

        if contract is None:
            peak_price = 0.0
            off_peak_price = 0.0
        else:
            peak_price = contract.peak_price or 0.0
            off_peak_price = contract.off_peak_price or 0.0

        measurements_by_module: dict[str, LegrandMeasurements] = {}
        water_measurements_by_module: dict[str, FluidMeasurements] = {}
        gas_measurements_by_module: dict[str, FluidMeasurements] = {}

        for module_id, points in points_by_module.items():
            module = modules.get(module_id)

            if module is None:
                continue

            if module.fluid_type is FluidType.ELECTRICITY:
                MeasurementProcessor.apply_tariffs(
                    points=points,
                    tariff_engine=tariff_engine,
                    observed_change=self.contract_boundary,
                )

                today_points = MeasurementProcessor.points_since(
                    points,
                    today_start,
                )
                week_points = MeasurementProcessor.points_since(
                    points,
                    week_start,
                )
                month_points = MeasurementProcessor.points_since(
                    points,
                    month_start,
                )
                year_points = MeasurementProcessor.points_since(
                    points,
                    year_start,
                )

                if not today_points:
                    previous_measurements = (
                        previous_data.measurements_by_module.get(module_id)
                        if previous_data is not None
                        else None
                    )

                    if module_id not in self._waiting_today_points:
                        _LOGGER.info(
                            "No current-day electricity points yet for %s; "
                            "using zero for today",
                            module_id,
                        )
                        self._waiting_today_points.add(module_id)

                    if year_points:
                        # Historical daily points remain valid even when the
                        # private API has not published today's first interval.
                        historical_measurements = (
                            MeasurementProcessor.build_measurements(
                                today_points=[],
                                week_points=week_points,
                                month_points=month_points,
                                year_points=year_points,
                                peak_price=peak_price,
                                off_peak_price=off_peak_price,
                                now=now,
                            )
                        )
                        if previous_measurements is not None:
                            cached = self._retain_recent_average(
                                previous_measurements, now
                            )
                            historical_measurements = replace(
                                historical_measurements,
                                average_power=cached.average_power,
                                average_power_timestamp=cached.average_power_timestamp,
                            )
                        measurements_by_module[module_id] = historical_measurements
                    elif previous_measurements is not None:
                        # No historical points are available either. Avoid
                        # presenting yesterday's totals as today's totals.
                        # Preserve only totals when their calendar period has
                        # not rolled over since the previous update.
                        measurements_by_module[module_id] = replace(
                            previous_measurements,
                            average_power=None,
                            average_power_timestamp=None,
                            energy_today=0.0,
                            energy_peak_today=0.0,
                            energy_off_peak_today=0.0,
                            cost_today=0.0,
                            cost_peak_today=0.0,
                            cost_off_peak_today=0.0,
                            energy_week=None,
                            energy_month=None,
                            energy_year=None,
                            cost_week=None,
                            cost_month=None,
                            cost_year=None,
                        )

                    continue

                if module_id in self._waiting_today_points:
                    _LOGGER.info(
                        "Current-day electricity points available for %s",
                        module_id,
                    )
                    self._waiting_today_points.remove(module_id)

                measurement = MeasurementProcessor.build_measurements(
                    today_points=today_points,
                    week_points=week_points,
                    month_points=month_points,
                    year_points=year_points,
                    peak_price=peak_price,
                    off_peak_price=off_peak_price,
                    now=now,
                )
                suspect = catch_up_timestamp(
                    module, modules, today_points_by_module, contract, now
                )
                blocked = self._suppressed_average.get(module_id)
                if suspect is not None and (blocked is None or suspect > blocked):
                    blocked = suspect
                    self._suppressed_average[module_id] = suspect
                    _LOGGER.warning(
                        "Probable EcoMeter energy catch-up: "
                        "average power unavailable; energy retained"
                    )
                source = measurement.average_power_timestamp
                if blocked is not None and source is not None and source <= blocked:
                    measurement = replace(
                        measurement, average_power=None, average_power_timestamp=None
                    )
                measurements_by_module[module_id] = measurement

            today_points = FluidMeasurementProcessor.points_since(
                points,
                today_start,
            )
            week_points = FluidMeasurementProcessor.points_since(
                points,
                week_start,
            )
            month_points = FluidMeasurementProcessor.points_since(
                points,
                month_start,
            )
            year_points = FluidMeasurementProcessor.points_since(
                points,
                year_start,
            )

            fluid_measurements = FluidMeasurementProcessor.build_measurements(
                today_points=today_points,
                week_points=week_points,
                month_points=month_points,
                year_points=year_points,
            )

            if module.fluid_type is FluidType.WATER:
                water_measurements_by_module[module_id] = fluid_measurements
            else:
                gas_measurements_by_module[module_id] = fluid_measurements

        if self.contract_boundary is not None:
            for module_id, value in measurements_by_module.items():
                points = points_by_module.get(module_id, [])
                measurements_by_module[module_id] = (
                    MeasurementProcessor.protect_contract_history(
                        value,
                        points,
                        self.contract_boundary,
                        today_start,
                        week_start,
                        month_start,
                        year_start,
                    )
                )

        if contract is None or tariff_engine is None:
            for module_id, value in measurements_by_module.items():
                points = points_by_module.get(module_id, [])
                measurements_by_module[module_id] = replace(
                    value,
                    energy_peak_today=None,
                    energy_off_peak_today=None,
                    cost_today=self._native_cost(points, today_start),
                    cost_peak_today=None,
                    cost_off_peak_today=None,
                    cost_week=self._native_cost(points, week_start),
                    cost_month=self._native_cost(points, month_start),
                    cost_year=self._native_cost(points, year_start),
                )

        total_module = MeasurementProcessor.find_total_module(modules)

        measurements = (
            measurements_by_module.get(total_module.id)
            if total_module is not None
            else None
        )

        projections = (
            MeasurementProcessor.build_projections(
                measurements=measurements,
                now=now,
            )
            if measurements is not None
            else None
        )

        return (
            measurements,
            measurements_by_module,
            water_measurements_by_module,
            gas_measurements_by_module,
            projections,
        )

    @staticmethod
    def _native_cost(points: list[EnergyPoint], start: datetime) -> float | None:
        """Preserve native costs only when every available point has a price."""
        period = MeasurementProcessor.points_since(points, start)
        if not period or any(point.price is None for point in period):
            return None
        return sum(point.price or 0.0 for point in period)

    @staticmethod
    def _retain_recent_average(
        measurements: LegrandMeasurements,
        now: datetime,
    ) -> LegrandMeasurements:
        """Keep a valid cached average until its original timestamp expires."""
        timestamp = measurements.average_power_timestamp
        if timestamp is None or measurements.average_power is None:
            return replace(
                measurements, average_power=None, average_power_timestamp=None
            )
        age = (now - timestamp).total_seconds()
        if age < 0 or age > MAX_AVERAGE_POWER_AGE_SECONDS:
            return replace(
                measurements, average_power=None, average_power_timestamp=None
            )
        return measurements

    def cached_energy_history(
        self,
        module_id: str,
        *,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, object]]:
        """Return decoded intervals from cache without additional API calls."""
        from .helpers.measurement_history import serialize_energy_history

        points = list(self._historical_points_by_module.get(module_id, []))
        if self._today_cache_date == dt_util.now().date():
            points.extend(self._today_points_by_module.get(module_id, []))
        return serialize_energy_history(points, start=start, end=end)

    @staticmethod
    def _cached_result(
        previous_data: LegrandEnergyData | None,
    ) -> tuple[
        LegrandMeasurements | None,
        dict[str, LegrandMeasurements],
        dict[str, FluidMeasurements],
        dict[str, FluidMeasurements],
        LegrandProjections | None,
    ]:
        """Return previously cached measurements when available."""
        if previous_data is None:
            return None, {}, {}, {}, None

        # Cached energy totals remain useful, but a failed poll cannot
        # establish that an interval-average power reading is still fresh.
        measurements = (
            MeasurementService._retain_recent_average(
                previous_data.measurements, dt_util.now()
            )
            if previous_data.measurements is not None
            else None
        )
        measurements_by_module = {
            module_id: MeasurementService._retain_recent_average(value, dt_util.now())
            for module_id, value in previous_data.measurements_by_module.items()
        }

        return (
            measurements,
            measurements_by_module,
            previous_data.water_measurements_by_module,
            previous_data.gas_measurements_by_module,
            previous_data.projections,
        )
