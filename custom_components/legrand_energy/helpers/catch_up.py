"""Identify probable total-meter catch-up without changing energy history."""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from ..models import FluidType, LegrandModule
from ..models.contract import Contract
from .energy_series import EnergyPoint
from .measurement_processor import MeasurementProcessor

MIN_CIRCUIT_ENERGY_WH = 100
MIN_SUSPECT_POWER_W = 20_000
CONTRACT_MULTIPLIER = 3


def _contract_power(contract: Contract | None) -> float | None:
    if contract is None or contract.power_threshold <= 0:
        return None
    unit = contract.power_unit.strip().lower()
    if unit in {"kva", "kw"}:
        return contract.power_threshold * 1000
    if unit in {"va", "w"}:
        return contract.power_threshold
    return None


def catch_up_timestamp(
    module: LegrandModule,
    modules: dict[str, LegrandModule],
    points_by_module: dict[str, list[EnergyPoint]],
    contract: Contract | None,
    now: datetime,
) -> datetime | None:
    """Flag only a large total interval preceded by two aligned zero intervals."""
    if (
        module.type != "NLE"
        or module.fluid_type is not FluidType.ELECTRICITY
        or module.bridge is None
        or not module.id.endswith("#5")
    ):
        return None

    nominal_power = _contract_power(contract)
    if nominal_power is None:
        return None

    points = points_by_module.get(module.id, [])
    latest = MeasurementProcessor.latest_average_power_point(points, now=now)
    if latest is None:
        return None
    power = MeasurementProcessor.average_power_for_point(latest)
    if power is None or power <= max(
        MIN_SUSPECT_POWER_W, CONTRACT_MULTIPLIER * nominal_power
    ):
        return None
    if latest.interval_seconds is None or latest.interval_seconds > 3600:
        return None

    circuits = [
        circuit.id
        for circuit in modules.values()
        if circuit.type == "NLE"
        and circuit.fluid_type is FluidType.ELECTRICITY
        and circuit.bridge == module.bridge
        and circuit.home_id == module.home_id
        and circuit.id.rsplit("#", 1)[-1] in {"0", "1", "2", "3", "4"}
    ]
    if not circuits:
        return None

    previous = sorted(
        (point for point in points if point.timestamp < latest.timestamp),
        key=lambda point: point.timestamp,
        reverse=True,
    )[:2]
    if len(previous) != 2:
        return None
    newer = latest
    for point in previous:
        step = point.interval_seconds
        if (
            point.energy != 0
            or step is None
            or not 0 < step <= 3600
            or newer.timestamp - point.timestamp != timedelta(seconds=step)
        ):
            return None

        energy = 0.0
        for circuit_id in circuits:
            aligned = [
                candidate
                for candidate in points_by_module.get(circuit_id, [])
                if candidate.timestamp == point.timestamp
                and candidate.interval_seconds == step
            ]
            if len(aligned) != 1:
                return None
            value = aligned[0].energy
            if not math.isfinite(value) or value < 0:
                return None
            energy += value
        if energy < MIN_CIRCUIT_ENERGY_WH:
            return None
        newer = point

    return latest.timestamp
