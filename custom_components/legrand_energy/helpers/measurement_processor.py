"""Measurement processing helpers."""

from __future__ import annotations

from calendar import isleap, monthrange
from dataclasses import replace
from datetime import datetime
from math import isfinite

from homeassistant.util import dt as dt_util

from ..models import (
    LegrandMeasurements,
    LegrandModule,
    LegrandProjections,
)
from ..tariff_engine import TariffEngine
from .energy_series import EnergyPoint
from .projections import project_today

SECONDS_PER_DAY = 24 * 60 * 60
MAX_AVERAGE_POWER_AGE_SECONDS = 90 * 60


class MeasurementProcessor:
    """Process electricity measurements and projections."""

    @staticmethod
    def apply_tariffs(
        *,
        points: list[EnergyPoint],
        tariff_engine: TariffEngine | None,
        observed_change: datetime | None = None,
    ) -> None:
        """Assign HP or HC tariff to every measurement point."""
        if tariff_engine is None and observed_change is None:
            return

        for point in points:
            if observed_change is not None and point.timestamp <= observed_change:
                point.tariff = None
                point.zone_id = None
                continue
            if tariff_engine is None:
                continue
            try:
                state = tariff_engine.state_at(dt_util.as_local(point.timestamp))
            except ValueError:
                continue

            point.tariff = "HC" if state.is_off_peak else "HP"
            point.zone_id = state.zone_id

    @staticmethod
    def protect_contract_history(
        value: LegrandMeasurements,
        points: list[EnergyPoint],
        boundary: datetime,
        today_start: datetime,
        week_start: datetime,
        month_start: datetime,
        year_start: datetime,
    ) -> LegrandMeasurements:
        """Do not reprice or reclassify periods spanning an unknown effective date."""
        changes: dict[str, float | None] = {}
        for name, start in (
            ("today", today_start),
            ("week", week_start),
            ("month", month_start),
            ("year", year_start),
        ):
            if start > boundary:
                continue
            selected = [point for point in points if point.timestamp >= start]
            changes[f"cost_{name}"] = (
                sum(point.price or 0.0 for point in selected)
                if selected
                and all(
                    point.price is not None and isfinite(point.price)
                    for point in selected
                )
                else None
            )
            if name == "today":
                complete = bool(selected) and all(
                    (point.peak_energy is not None or point.off_peak_energy is not None)
                    and (point.peak_energy or 0.0) >= 0
                    and (point.off_peak_energy or 0.0) >= 0
                    and abs(
                        (point.peak_energy or 0.0)
                        + (point.off_peak_energy or 0.0)
                        - point.energy
                    )
                    < 0.01
                    for point in selected
                )
                changes.update(
                    energy_peak_today=(
                        sum(point.peak_energy or 0.0 for point in selected) / 1000
                        if complete
                        else None
                    ),
                    energy_off_peak_today=(
                        sum(point.off_peak_energy or 0.0 for point in selected) / 1000
                        if complete
                        else None
                    ),
                    cost_peak_today=None,
                    cost_off_peak_today=None,
                )
        return replace(
            value,
            cost_today=changes.get("cost_today", value.cost_today),
            cost_week=changes.get("cost_week", value.cost_week),
            cost_month=changes.get("cost_month", value.cost_month),
            cost_year=changes.get("cost_year", value.cost_year),
            energy_peak_today=changes.get("energy_peak_today", value.energy_peak_today),
            energy_off_peak_today=changes.get(
                "energy_off_peak_today", value.energy_off_peak_today
            ),
            cost_peak_today=changes.get("cost_peak_today", value.cost_peak_today),
            cost_off_peak_today=changes.get(
                "cost_off_peak_today", value.cost_off_peak_today
            ),
        )

    @classmethod
    def build_measurements(
        cls,
        *,
        today_points: list[EnergyPoint],
        week_points: list[EnergyPoint],
        month_points: list[EnergyPoint],
        year_points: list[EnergyPoint],
        peak_price: float,
        off_peak_price: float,
        now: datetime | None = None,
    ) -> LegrandMeasurements:
        """Build measurements for one electricity module."""
        energy_today_wh = cls.total_energy(today_points)

        energy_peak_today_wh = cls.energy_for_tariff(
            today_points,
            "HP",
        )

        energy_off_peak_today_wh = cls.energy_for_tariff(
            today_points,
            "HC",
        )

        cost_peak_today = (energy_peak_today_wh / 1000) * peak_price
        cost_off_peak_today = (energy_off_peak_today_wh / 1000) * off_peak_price
        cost_today = cost_peak_today + cost_off_peak_today

        energy_week_wh = cls.total_energy(week_points)
        energy_month_wh = cls.total_energy(month_points)
        energy_year_wh = cls.total_energy(year_points)

        cost_week = cls.calculate_cost(
            week_points,
            peak_price=peak_price,
            off_peak_price=off_peak_price,
        )

        cost_month = cls.calculate_cost(
            month_points,
            peak_price=peak_price,
            off_peak_price=off_peak_price,
        )

        cost_year = cls.calculate_cost(
            year_points,
            peak_price=peak_price,
            off_peak_price=off_peak_price,
        )

        return LegrandMeasurements(
            average_power=cls.latest_average_power(today_points, now=now),
            average_power_timestamp=cls.latest_average_power_timestamp(
                today_points, now=now
            ),
            energy_today=(energy_today_wh / 1000),
            energy_peak_today=(energy_peak_today_wh / 1000),
            energy_off_peak_today=(energy_off_peak_today_wh / 1000),
            energy_week=(energy_week_wh / 1000),
            energy_month=(energy_month_wh / 1000),
            energy_year=(energy_year_wh / 1000),
            cost_today=cost_today,
            cost_peak_today=cost_peak_today,
            cost_off_peak_today=(cost_off_peak_today),
            cost_week=cost_week,
            cost_month=cost_month,
            cost_year=cost_year,
        )

    @staticmethod
    def average_power_for_point(point: EnergyPoint) -> float | None:
        """Convert interval energy (Wh) to average power (W), when valid."""
        interval = point.interval_seconds
        if interval is None or interval <= 0:
            return None
        if not 0 <= point.energy < float("inf"):
            return None
        return point.energy * 3600 / interval

    @classmethod
    def latest_average_power_point(
        cls, points: list[EnergyPoint], *, now: datetime | None
    ) -> EnergyPoint | None:
        """Find the most recent valid interval within the 90-minute grace period."""
        if now is None:
            return None
        for point in sorted(points, key=lambda item: item.timestamp, reverse=True):
            age = (now - point.timestamp).total_seconds()
            if age < 0:
                continue
            if age > MAX_AVERAGE_POWER_AGE_SECONDS:
                return None
            if cls.average_power_for_point(point) is not None:
                return point
        return None

    @classmethod
    def latest_average_power(
        cls, points: list[EnergyPoint], *, now: datetime | None
    ) -> float | None:
        """Return the latest valid interval average within 90 minutes."""
        point = cls.latest_average_power_point(points, now=now)
        return cls.average_power_for_point(point) if point is not None else None

    @classmethod
    def latest_average_power_timestamp(
        cls, points: list[EnergyPoint], *, now: datetime | None
    ) -> datetime | None:
        """Return the source timestamp, never the Home Assistant poll time."""
        point = cls.latest_average_power_point(points, now=now)
        return point.timestamp if point is not None else None

    @staticmethod
    def total_energy(
        points: list[EnergyPoint],
    ) -> float:
        """Return total energy in Wh."""
        return sum(point.energy for point in points)

    @staticmethod
    def energy_for_tariff(
        points: list[EnergyPoint],
        tariff: str,
    ) -> float:
        """Return energy in Wh for a tariff."""
        return sum(point.energy for point in points if point.tariff == tariff)

    @classmethod
    def calculate_cost(
        cls,
        points: list[EnergyPoint],
        *,
        peak_price: float,
        off_peak_price: float,
    ) -> float:
        """Calculate total cost from HP and HC energy."""
        if points and all(point.price is not None for point in points):
            return sum(point.price or 0.0 for point in points)

        peak_energy_wh = cls.energy_for_tariff(
            points,
            "HP",
        )

        off_peak_energy_wh = cls.energy_for_tariff(
            points,
            "HC",
        )

        return (peak_energy_wh / 1000) * peak_price + (
            off_peak_energy_wh / 1000
        ) * off_peak_price

    @classmethod
    def build_projections(
        cls,
        *,
        measurements: LegrandMeasurements,
        now: datetime,
    ) -> LegrandProjections:
        """Build day and month projections for the main total module."""
        today_projection = project_today(
            (measurements.energy_today or 0.0) * 1000,
            measurements.cost_today or 0.0,
            now,
        )

        (
            projected_energy_month,
            projected_cost_month,
        ) = cls.project_month(
            now=now,
            energy_month=(measurements.energy_month),
            cost_month=(measurements.cost_month),
        )

        projected_energy_year, projected_cost_year = cls.project_year(
            now=now,
            energy_year=measurements.energy_year,
            cost_year=measurements.cost_year,
        )

        return LegrandProjections(
            energy_end_of_day=(today_projection.projected_energy / 1000),
            energy_end_of_month=(projected_energy_month),
            energy_end_of_year=projected_energy_year,
            cost_end_of_day=(
                today_projection.projected_cost
                if measurements.cost_today is not None
                else None
            ),
            cost_end_of_month=(projected_cost_month),
            cost_end_of_year=projected_cost_year,
        )

    @staticmethod
    def points_since(
        points: list[EnergyPoint],
        start: datetime,
    ) -> list[EnergyPoint]:
        """Return points at or after a local datetime."""
        return [point for point in points if dt_util.as_local(point.timestamp) >= start]

    @staticmethod
    def project_month(
        *,
        now: datetime,
        energy_month: float | None,
        cost_month: float | None,
    ) -> tuple[
        float | None,
        float | None,
    ]:
        """Project current month totals from elapsed month time."""
        days_in_month = monthrange(
            now.year,
            now.month,
        )[1]

        seconds_today = now.hour * 3600 + now.minute * 60 + now.second
        elapsed_days = now.day - 1 + seconds_today / SECONDS_PER_DAY

        if elapsed_days <= 0:
            return None, None

        factor = days_in_month / elapsed_days

        projected_energy = energy_month * factor if energy_month is not None else None
        projected_cost = cost_month * factor if cost_month is not None else None

        return (
            projected_energy,
            projected_cost,
        )

    @staticmethod
    def project_year(
        *,
        now: datetime,
        energy_year: float | None,
        cost_year: float | None,
    ) -> tuple[float | None, float | None]:
        """Project current year totals from elapsed year time."""
        days_in_year = 366 if isleap(now.year) else 365
        seconds_today = now.hour * 3600 + now.minute * 60 + now.second
        elapsed_days = now.timetuple().tm_yday - 1 + seconds_today / SECONDS_PER_DAY

        if elapsed_days <= 0:
            return None, None

        factor = days_in_year / elapsed_days

        return (
            energy_year * factor if energy_year is not None else None,
            cost_year * factor if cost_year is not None else None,
        )

    @staticmethod
    def find_total_module(
        modules: dict[str, LegrandModule],
    ) -> LegrandModule | None:
        """Return the total electricity module."""
        circuits = [module for module in modules.values() if module.bridge is not None]

        for module in circuits:
            if module.id.endswith("#5"):
                return module

        for module in circuits:
            if module.name.casefold() == "total":
                return module

        return circuits[0] if circuits else None
