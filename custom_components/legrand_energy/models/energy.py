"""Data models for Legrand Energy."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime

from homeassistant.util import dt as dt_util

from ..tariff_engine import TariffState
from .contract import Contract
from .fluid import FluidType
from .fluid_measurements import FluidMeasurements


@dataclass(frozen=True, slots=True)
class LegrandModule:
    """Represent a Legrand Energy module."""

    id: str
    name: str
    type: str
    fluid_type: FluidType = FluidType.ELECTRICITY
    bridge: str | None = None
    room: str | None = None
    setup_date: int | None = None
    home_id: str | None = None


@dataclass(frozen=True, slots=True)
class LegrandMeasurements:
    """Represent calculated energy measurements."""

    average_power: float | None = None
    average_power_timestamp: datetime | None = None

    energy_today: float | None = None
    energy_peak_today: float | None = None
    energy_off_peak_today: float | None = None

    energy_week: float | None = None
    energy_month: float | None = None
    energy_year: float | None = None

    cost_today: float | None = None
    cost_peak_today: float | None = None
    cost_off_peak_today: float | None = None

    cost_week: float | None = None
    cost_month: float | None = None
    cost_year: float | None = None


@dataclass(frozen=True, slots=True)
class LegrandProjections:
    """Represent projected energy values."""

    energy_end_of_day: float | None = None
    energy_end_of_month: float | None = None
    energy_end_of_year: float | None = None
    cost_end_of_day: float | None = None
    cost_end_of_month: float | None = None
    cost_end_of_year: float | None = None


@dataclass(frozen=True, slots=True)
class LegrandEnergyData:
    """Represent all data exposed by the coordinator."""

    modules: dict[str, LegrandModule]
    contract: Contract | None = None
    tariff: TariffState | None = None
    measurements: LegrandMeasurements | None = None
    measurements_by_module: dict[str, LegrandMeasurements] = field(default_factory=dict)
    water_measurements_by_module: dict[str, FluidMeasurements] = field(
        default_factory=dict
    )
    gas_measurements_by_module: dict[str, FluidMeasurements] = field(
        default_factory=dict
    )
    projections: LegrandProjections | None = None

    homes: dict[str, LegrandEnergyData] = field(default_factory=dict)

    def for_module(self, module: LegrandModule | None) -> LegrandEnergyData:
        """Return the data scoped to a module's home."""
        if module is not None and module.home_id is not None and self.homes:
            home = self.homes.get(module.home_id)
            if home is None:
                return LegrandEnergyData(modules={})
            parent = module.bridge or module.id
            circuits = {
                key: value
                for key, value in home.modules.items()
                if value.bridge == parent
            }
            from ..helpers.measurement_processor import MeasurementProcessor

            total = MeasurementProcessor.find_total_module(circuits)
            measurements = (
                home.measurements_by_module.get(total.id) if total else None
            )
            if measurements is home.measurements:
                return home
            return replace(
                home,
                measurements=measurements,
                projections=(
                    MeasurementProcessor.build_projections(
                        measurements=measurements, now=dt_util.now()
                    )
                    if measurements is not None
                    else None
                ),
            )
        return self

    def module_measurements(
        self,
        module: LegrandModule,
    ) -> LegrandMeasurements | FluidMeasurements | None:
        """Return measurements for the requested module."""
        if module.fluid_type is FluidType.ELECTRICITY:
            return self.measurements_by_module.get(module.id)

        if module.fluid_type is FluidType.WATER:
            return self.water_measurements_by_module.get(module.id)

        return self.gas_measurements_by_module.get(module.id)
