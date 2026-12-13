"""Tests for electricity and fluid measurement orchestration."""

from datetime import UTC, datetime, timedelta
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from custom_components.legrand_energy import measurement_service as service_module
from custom_components.legrand_energy.helpers.energy_series import EnergyPoint
from custom_components.legrand_energy.measurement_service import MeasurementService
from custom_components.legrand_energy.models import (
    FluidType,
    LegrandEnergyData,
    LegrandMeasurements,
    LegrandModule,
)
from custom_components.legrand_energy.models.contract import Contract
from custom_components.legrand_energy.private_api import (
    LegrandPrivateApi,
    LegrandPrivateApiError,
)

ELECTRICITY_MODULE_ID = "00:04:74:12:24:d4#5"
WATER_MODULE_ID = "00:04:74:12:24:d4#8"
GAS_MODULE_ID = "00:04:74:12:24:d4#6"


def _response(
    module_id: str,
    *points: tuple[datetime, float, float],
) -> dict[str, Any]:
    """Build a minimal Home Control electricity response."""
    return {
        "body": {
            "home": {
                "modules": [
                    {
                        "id": module_id,
                        "measures": [
                            {
                                "beg_time": int(timestamp.timestamp()),
                                "step_time": 300,
                                "value": [
                                    [None, energy, None, None, price, None, None]
                                ],
                            }
                            for timestamp, energy, price in points
                        ],
                    }
                ]
            }
        }
    }


def _empty_response(module_id: str) -> dict[str, Any]:
    """Build a response containing a module without measurements."""
    return {
        "body": {
            "home": {
                "modules": [
                    {
                        "id": module_id,
                        "measures": [],
                    }
                ]
            }
        }
    }


class FakePrivateApi:
    """Return controlled historical and current-day responses."""

    def __init__(self) -> None:
        """Initialize recorded calls and failures."""
        self.calls: list[dict[str, Any]] = []
        self.historical_failures = 0

    async def get_fluid_measures(self, **kwargs: Any) -> dict[str, Any]:
        """Return data matching the requested scale and fluid type."""
        self.calls.append(kwargs)

        fluid_type = kwargs["fluid_type"]
        module_id = kwargs["modules"][0][0]

        if fluid_type is FluidType.WATER:
            return _empty_response(module_id)

        if fluid_type is FluidType.GAS:
            return _empty_response(module_id)

        if kwargs["scale"] == "1day":
            if self.historical_failures:
                self.historical_failures -= 1
                raise LegrandPrivateApiError("temporary historical failure")

            return _response(
                module_id,
                (datetime(2026, 7, 1, tzinfo=UTC), 10_000.0, 2.0),
                (datetime(2026, 7, 28, tzinfo=UTC), 2_000.0, 0.4),
            )

        return _response(
            module_id,
            (datetime(2026, 7, 31, 12, tzinfo=UTC), 1_000.0, 0.2),
        )


def _modules() -> dict[str, LegrandModule]:
    """Return the total electricity module."""
    return {
        ELECTRICITY_MODULE_ID: LegrandModule(
            id=ELECTRICITY_MODULE_ID,
            name="Total",
            type="NLE",
            fluid_type=FluidType.ELECTRICITY,
            bridge="bridge-id",
        )
    }


def _modules_with_fluids() -> dict[str, LegrandModule]:
    """Return electricity, water, and gas modules."""
    return {
        ELECTRICITY_MODULE_ID: LegrandModule(
            id=ELECTRICITY_MODULE_ID,
            name="Total",
            type="NLE",
            fluid_type=FluidType.ELECTRICITY,
            bridge="bridge-id",
        ),
        WATER_MODULE_ID: LegrandModule(
            id=WATER_MODULE_ID,
            name="Eau froide",
            type="NLE",
            fluid_type=FluidType.WATER,
            bridge="bridge-id",
        ),
        GAS_MODULE_ID: LegrandModule(
            id=GAS_MODULE_ID,
            name="Gaz",
            type="NLE",
            fluid_type=FluidType.GAS,
            bridge="bridge-id",
        ),
    }


async def _update(service: MeasurementService) -> None:
    """Run one electricity measurement update."""
    await service.async_get_all(
        home_id="home-id",
        modules=_modules(),
        contract=None,
        tariff_engine=None,
        previous_data=None,
    )


@pytest.mark.asyncio
async def test_fetches_year_history_and_current_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Build each period from year history plus current-day data."""
    now = datetime(2026, 7, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: now)

    api = FakePrivateApi()
    service = MeasurementService(cast(LegrandPrivateApi, api))

    (
        measurements,
        _,
        _,
        _,
        _,
    ) = await service.async_get_all(
        home_id="home-id",
        modules=_modules(),
        contract=None,
        tariff_engine=None,
        previous_data=None,
    )

    assert [call["scale"] for call in api.calls] == ["1day", "5min"]
    assert api.calls[0]["date_begin"] == int(
        datetime(2026, 1, 1, tzinfo=UTC).timestamp()
    )

    assert measurements is not None
    assert measurements.energy_today == 1.0
    assert measurements.energy_week == 3.0
    assert measurements.energy_month == 13.0
    assert measurements.energy_year == 13.0
    assert measurements.cost_month == pytest.approx(2.6)
    assert measurements.cost_year == pytest.approx(2.6)


@pytest.mark.asyncio
async def test_reuses_history_cache_during_same_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fetch history once while current-day data keeps refreshing."""
    now = datetime(2026, 7, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: now)

    api = FakePrivateApi()
    service = MeasurementService(cast(LegrandPrivateApi, api))

    await _update(service)
    await _update(service)

    assert [call["scale"] for call in api.calls] == [
        "1day",
        "5min",
        "5min",
    ]


@pytest.mark.asyncio
async def test_refreshes_history_after_day_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refresh history when the calendar day changes."""
    current_now = datetime(2026, 7, 31, 23, 59, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: current_now)

    api = FakePrivateApi()
    service = MeasurementService(cast(LegrandPrivateApi, api))

    await _update(service)

    current_now += timedelta(minutes=2)
    await _update(service)

    assert [call["scale"] for call in api.calls] == [
        "1day",
        "5min",
        "1day",
        "5min",
    ]


@pytest.mark.asyncio
async def test_retries_failed_history_after_fifteen_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Delay historical retries while current-day refreshes continue."""
    current_now = datetime(2026, 7, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: current_now)

    api = FakePrivateApi()
    api.historical_failures = 1
    service = MeasurementService(cast(LegrandPrivateApi, api))

    await _update(service)

    current_now += timedelta(minutes=10)
    await _update(service)

    current_now += timedelta(minutes=5)
    await _update(service)

    assert [call["scale"] for call in api.calls] == [
        "1day",
        "5min",
        "5min",
        "1day",
        "5min",
    ]


@pytest.mark.asyncio
async def test_empty_water_and_gas_measurements_return_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Expose zero consumption when fluid modules contain no measurements."""
    now = datetime(2026, 7, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: now)

    api = FakePrivateApi()
    service = MeasurementService(cast(LegrandPrivateApi, api))

    (
        _,
        _,
        water_measurements,
        gas_measurements,
        _,
    ) = await service.async_get_all(
        home_id="home-id",
        modules=_modules_with_fluids(),
        contract=None,
        tariff_engine=None,
        previous_data=None,
    )

    water = water_measurements[WATER_MODULE_ID]
    gas = gas_measurements[GAS_MODULE_ID]

    assert water.consumption_today == 0.0
    assert water.consumption_week == 0.0
    assert water.consumption_month == 0.0
    assert water.consumption_year == 0.0

    assert water.cost_today == 0.0
    assert water.cost_week == 0.0
    assert water.cost_month == 0.0
    assert water.cost_year == 0.0

    assert gas.consumption_today == 0.0
    assert gas.consumption_week == 0.0
    assert gas.consumption_month == 0.0
    assert gas.consumption_year == 0.0

    assert gas.cost_today == 0.0
    assert gas.cost_week == 0.0
    assert gas.cost_month == 0.0
    assert gas.cost_year == 0.0


def test_cached_result_invalidates_average_power_without_mutating_cache() -> None:
    """A failed poll must not present an old average as a fresh reading."""
    old = LegrandMeasurements(average_power=250.0, energy_today=4.2)
    previous = LegrandEnergyData(
        modules=_modules(),
        measurements=old,
        measurements_by_module={ELECTRICITY_MODULE_ID: old},
    )

    total, circuits, _, _, _ = MeasurementService._cached_result(previous)

    assert total is not None
    assert total.average_power is None
    assert total.energy_today == 4.2
    assert circuits[ELECTRICITY_MODULE_ID].average_power is None
    assert circuits[ELECTRICITY_MODULE_ID].energy_today == 4.2
    assert previous.measurements is old
    assert old.average_power == 250.0


def test_cached_result_without_previous_data() -> None:
    """Missing cache must produce empty measurements."""
    assert MeasurementService._cached_result(None) == (None, {}, {}, {}, None)


@pytest.mark.parametrize(
    ("age_seconds", "expected_power"),
    [
        (0, 250.0),
        (600, 250.0),
        (3599, 250.0),
        (3600, 250.0),
        (3601, 250.0),
        (4680, 250.0),
        (5400, 250.0),
        (5401, None),
        (-1, None),
    ],
)
def test_retain_recent_average_respects_original_timestamp(
    age_seconds: int, expected_power: float | None
) -> None:
    """Keep cached power through 90 minutes, without refreshing its timestamp."""
    now = datetime(2026, 11, 4, 12, tzinfo=UTC)
    timestamp = now - timedelta(seconds=age_seconds)
    previous = LegrandMeasurements(
        average_power=250.0,
        average_power_timestamp=timestamp,
        energy_today=4.2,
    )

    result = MeasurementService._retain_recent_average(previous, now)

    assert result.average_power == expected_power
    assert result.average_power_timestamp == (
        timestamp if expected_power is not None else None
    )
    assert result.energy_today == 4.2
    assert previous.average_power == 250.0
    assert previous.average_power_timestamp == timestamp


@pytest.mark.parametrize(
    ("power", "timestamp"),
    [
        (None, datetime(2026, 11, 4, 12, tzinfo=UTC)),
        (250.0, None),
    ],
)
def test_retain_recent_average_rejects_incomplete_cache(
    power: float | None, timestamp: datetime | None
) -> None:
    """A cached average requires both its value and source timestamp."""
    previous = LegrandMeasurements(
        average_power=power, average_power_timestamp=timestamp
    )

    result = MeasurementService._retain_recent_average(
        previous, datetime(2026, 11, 4, 12, tzinfo=UTC)
    )

    assert result.average_power is None
    assert result.average_power_timestamp is None


def test_cached_result_preserves_recent_circuit_and_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep recent cached averages for both total and individual circuits."""
    now = datetime(2026, 11, 4, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: now)
    timestamp = now - timedelta(minutes=78)
    previous_measurements = LegrandMeasurements(
        average_power=320.0,
        average_power_timestamp=timestamp,
        energy_today=3.5,
    )
    previous = LegrandEnergyData(
        modules=_modules(),
        measurements=previous_measurements,
        measurements_by_module={ELECTRICITY_MODULE_ID: previous_measurements},
    )

    total, circuits, _, _, _ = MeasurementService._cached_result(previous)

    assert total is not None
    assert total.average_power == 320.0
    assert total.average_power_timestamp == timestamp
    assert circuits[ELECTRICITY_MODULE_ID].average_power == 320.0
    assert circuits[ELECTRICITY_MODULE_ID].average_power_timestamp == timestamp
    assert circuits[ELECTRICITY_MODULE_ID].energy_today == 3.5


async def test_cached_energy_history_combines_history_and_today_without_refetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Chart history uses already decoded Netatmo data, not another API call."""
    now = datetime(2026, 7, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: now)
    api = FakePrivateApi()
    service = MeasurementService(cast(LegrandPrivateApi, api))
    await _update(service)
    calls_before = len(api.calls)

    rows = service.cached_energy_history(
        ELECTRICITY_MODULE_ID,
        start=datetime(2026, 7, 1, tzinfo=UTC),
        end=now + timedelta(minutes=1),
    )

    assert [row["energy_kwh"] for row in rows] == [10.0, 2.0, 1.0]
    assert [row["interval_seconds"] for row in rows] == [300, 300, 300]
    assert len(api.calls) == calls_before


@pytest.mark.asyncio
async def test_cached_energy_history_ignores_stale_today_after_midnight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Yesterday's intraday cache must not be reused as today's data."""
    current_now = datetime(2026, 7, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: current_now)
    api = FakePrivateApi()
    service = MeasurementService(cast(LegrandPrivateApi, api))
    await _update(service)

    current_now += timedelta(days=1)
    rows = service.cached_energy_history(
        ELECTRICITY_MODULE_ID,
        start=datetime(2026, 7, 1, tzinfo=UTC),
        end=current_now + timedelta(minutes=1),
    )

    assert [row["energy_kwh"] for row in rows] == [10.0, 2.0]


def test_cached_energy_history_empty_before_first_poll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unpopulated cache yields an empty chart rather than fabricated data."""
    now = datetime(2026, 7, 31, 12, tzinfo=UTC)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: now)
    service = MeasurementService(cast(LegrandPrivateApi, FakePrivateApi()))
    assert (
        service.cached_energy_history(
            ELECTRICITY_MODULE_ID,
            start=now - timedelta(days=1),
            end=now,
        )
        == []
    )


@pytest.mark.parametrize(
    ("prices", "expected"),
    [
        ([], None),
        ([None], None),
        ([0.2, None], None),
        ([0.0], 0.0),
        ([0.2, 0.4], 0.6),
    ],
)
def test_native_cost_requires_complete_prices(prices, expected) -> None:
    start = datetime(2026, 7, 31, tzinfo=UTC)
    points = [
        EnergyPoint(timestamp=start, energy=100.0, price=price) for price in prices
    ]
    result = MeasurementService._native_cost(points, start)
    if expected is None:
        assert result is None
    else:
        assert result == pytest.approx(expected)


def test_native_cost_excludes_previous_period() -> None:
    start = datetime(2026, 7, 31, tzinfo=UTC)
    points = [
        EnergyPoint(timestamp=start - timedelta(days=1), energy=100.0),
        EnergyPoint(timestamp=start, energy=100.0, price=0.25),
    ]
    assert MeasurementService._native_cost(points, start) == 0.25


@pytest.mark.asyncio
async def test_catch_up_preserves_totals_costs_history_and_recovers(monkeypatch):
    start = datetime(2026, 12, 11, 9, 27, 30, tzinfo=UTC)
    now = start + timedelta(minutes=65)
    monkeypatch.setattr(service_module.dt_util, "now", lambda: now)
    api = AsyncMock()
    service = MeasurementService(api)
    modules = {
        f"meter#{i}": LegrandModule(
            id=f"meter#{i}", name="Circuit", type="NLE", bridge="meter"
        )
        for i in range(6)
    }
    contract = Contract(
        id="contract",
        type="electricity",
        tariff="base",
        tariff_option="base",
        power_threshold=6,
        power_unit="kVA",
        peak_price=0.2159,
        off_peak_price=0.1438,
        zones=[],
        timetable=[],
    )
    native = {
        0: [172, 269, 293],
        1: [167, 151, 117],
        2: [0, 0, 0],
        3: [0, 0, 0],
        4: [0, 0, 0],
        5: [0, 0, 60052],
    }

    async def get_measures(**kwargs):
        if kwargs["scale"] == "1day":
            return {"body": {"home": {"modules": []}}}
        return {
            "body": {
                "home": {
                    "modules": [
                        {
                            "id": f"meter#{i}",
                            "measures": [
                                {
                                    "beg_time": int(start.timestamp()),
                                    "step_time": 1800,
                                    "value": [
                                        [
                                            None,
                                            None,
                                            energy,
                                            None,
                                            None,
                                            energy * 0.0002159,
                                            None,
                                        ]
                                        for energy in values
                                    ],
                                }
                            ],
                        }
                        for i, values in native.items()
                    ]
                }
            }
        }

    api.get_fluid_measures.side_effect = get_measures
    result = await service.async_get_all(
        home_id="home",
        modules=modules,
        contract=contract,
        tariff_engine=None,
        previous_data=None,
    )
    total, circuits, _, _, _ = result
    assert total is not None
    assert total.average_power is None
    assert total.energy_today == pytest.approx(60.052)
    assert total.energy_year == pytest.approx(60.052)
    assert total.cost_today == pytest.approx(60.052 * 0.2159)
    assert circuits["meter#5"].average_power is None
    assert circuits["meter#0"].average_power == 586
    history = service.cached_energy_history(
        "meter#5", start=start, end=now + timedelta(seconds=1)
    )
    assert history[-1]["energy_kwh"] == pytest.approx(60.052)
    native[5].append(507)
    for i in range(5):
        native[i].append(0)
    now += timedelta(minutes=30)
    total, circuits, _, _, _ = await service.async_get_all(
        home_id="home",
        modules=modules,
        contract=contract,
        tariff_engine=None,
        previous_data=None,
    )
    assert total is not None
    assert total.average_power == 1014
    assert total.energy_today == pytest.approx(60.559)
