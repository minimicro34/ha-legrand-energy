"""Regression tests for contract snapshots, persistence and history boundaries."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from custom_components.legrand_energy.contract_monitor import (
    ContractMonitor,
    contract_snapshot,
    off_peak_windows,
    schedule_label,
)
from custom_components.legrand_energy.contract_parser import parse_contract
from custom_components.legrand_energy.contract_service import ContractService
from custom_components.legrand_energy.helpers.energy_series import EnergyPoint
from custom_components.legrand_energy.helpers.measurement_processor import (
    MeasurementProcessor,
)
from custom_components.legrand_energy.models.contract import (
    Contract,
    TariffPeriod,
    TariffZone,
)
from custom_components.legrand_energy.models.energy import LegrandMeasurements
from custom_components.legrand_energy.tariff_engine import TariffEngine


def make_contract(price: float = 0.2159, offset: int = 4) -> Contract:
    """Construct two daily HC windows."""
    return Contract(
        id="private-id",
        type="electricity",
        tariff="custom",
        tariff_option="peak_and_off_peak",
        power_threshold=6,
        power_unit="kVA",
        peak_price=price,
        off_peak_price=0.1438,
        zones=[TariffZone(0, price, "peak"), TariffZone(1, 0.1438, "off_peak")],
        timetable=[
            TariffPeriod(zone, day * 1440 + minute)
            for day in range(7)
            for zone, minute in [(1, offset), (0, 334), (1, 874), (0, 1024)]
        ],
    )


def test_schedule_normalization() -> None:
    contract = make_contract()
    snapshot = contract_snapshot(contract)
    assert snapshot is not None
    assert off_peak_windows(snapshot) == [["00:04–05:34", "14:34–17:04"]] * 7
    assert schedule_label(snapshot) == "00:04–05:34 · 14:34–17:04"
    contract.zones.reverse()
    contract.timetable.reverse()
    contract.timetable.append(TariffPeriod(0, 400))
    contract.timetable.append(TariffPeriod(1, 4))
    assert contract_snapshot(contract) == snapshot
    contract.id = "different-private-id"
    assert contract_snapshot(contract) == snapshot
    contract.timetable.append(TariffPeriod(1, 1200))
    changed = contract_snapshot(contract)
    assert changed is not None
    assert schedule_label(changed) == "weekly"
    assert off_peak_windows(changed)[0][-1] == "20:00–24:00"


def test_midnight_and_week_wrap() -> None:
    contract = make_contract()
    contract.timetable = [TariffPeriod(0, 360), TariffPeriod(1, 9960)]
    snapshot = contract_snapshot(contract)
    assert snapshot is not None
    assert off_peak_windows(snapshot)[0] == ["00:00–06:00"]
    assert off_peak_windows(snapshot)[-1] == ["22:00–24:00"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("power_threshold", 0),
        ("power_threshold", True),
        ("power_threshold", float("inf")),
        ("power_unit", ""),
        ("tariff", ""),
        ("tariff_option", ""),
        ("zones", []),
        ("timetable", []),
    ],
)
def test_incomplete_snapshots(field, value) -> None:
    contract = make_contract()
    setattr(contract, field, value)
    assert contract_snapshot(contract) is None


def test_invalid_zones_and_transitions() -> None:
    assert contract_snapshot(None) is None
    for zone in (
        TariffZone(0, 0.1, "off_peak"),
        TariffZone(2, float("nan"), "peak"),
        TariffZone(2, 0.1, ""),
    ):
        contract = make_contract()
        contract.zones.append(zone)
        assert contract_snapshot(contract) is None
    for period in (
        TariffPeriod(99, 123),
        TariffPeriod(0, -1),
        TariffPeriod(0, 10080),
        TariffPeriod(0, 4),
    ):
        contract = make_contract()
        contract.timetable.append(period)
        assert contract_snapshot(contract) is None
    contract = make_contract()
    contract.timetable = [TariffPeriod(0, 0)]
    assert contract_snapshot(contract) is None
    contract.tariff_option = "base"
    snapshot = contract_snapshot(contract)
    assert snapshot is not None
    assert off_peak_windows(snapshot) == [[]] * 7


@pytest.mark.asyncio
async def test_persistent_changes_and_home_isolation(hass) -> None:
    stores = {}

    def store_for(home_id):
        return stores.setdefault(
            home_id,
            MagicMock(async_load=AsyncMock(return_value=None), async_save=AsyncMock()),
        )

    monitor = ContractMonitor(hass, "entry")
    events = []
    hass.bus.async_listen("legrand_energy_contract_changed", events.append)
    with patch.object(monitor, "_store", side_effect=store_for):
        await monitor.async_observe("a", None)
        assert monitor.reading("a") is None
        assert monitor.boundary("a") is None
        await monitor.async_observe("a", make_contract())
        await monitor.async_observe("b", make_contract(0.3))
        assert monitor.reading("a")["change_id"] == "initial"
        await monitor.async_observe("a", make_contract())
        stores["a"].async_save.assert_awaited_once()
        await monitor.async_observe("a", make_contract(0.25))
        changed = monitor.reading("a")
        assert changed["previous"]["prices"] != changed["current"]["prices"]
        assert monitor.boundary("a") is not None
        assert monitor.reading("b")["change_id"] == "initial"
        await hass.async_block_till_done()
        assert len(events) == 1
        assert events[0].data["change_id"] == changed["change_id"]
        await monitor.async_observe("a", None)
        await monitor.async_observe("a", make_contract(0.25))
        assert monitor.reading("a") == changed
    restarted = ContractMonitor(hass, "entry")
    stores["a"].async_load.return_value = changed
    with patch.object(restarted, "_store", side_effect=store_for):
        await restarted.async_observe("a", make_contract(0.25))
        assert restarted.reading("a") == changed
        assert restarted.boundary("a") == monitor.boundary("a")
        await restarted.async_observe("a", make_contract(0.25, 30))
        assert restarted.reading("a")["change_id"] != changed["change_id"]
        await restarted.async_observe("a", make_contract(0.25))
        assert restarted.reading("a")["change_id"] != changed["change_id"]
    await hass.async_block_till_done()
    assert len(events) == 3


def payload(price: float = 0.2159) -> dict:
    contract = make_contract(price)
    return {
        "body": {
            "contracts": [
                {
                    "id": contract.id,
                    "type": contract.type,
                    "tariff": contract.tariff,
                    "tariff_option": contract.tariff_option,
                    "power_threshold": contract.power_threshold,
                    "contract_power_unit": contract.power_unit,
                    "zones": [
                        {"id": z.id, "price": z.price, "price_type": z.price_type}
                        for z in contract.zones
                    ],
                    "timetable": [
                        {"zone_id": p.zone_id, "m_offset": p.minute_offset}
                        for p in contract.timetable
                    ],
                    "seasons": [],
                    "private_unknown_field": "never expose this",
                }
            ]
        }
    }


@pytest.mark.asyncio
async def test_hourly_refresh_replaces_schedule_and_preserves_valid_cache() -> None:
    api = MagicMock()
    api.getcontracts = AsyncMock(return_value=payload())
    service = ContractService(api)
    now = datetime(2026, 12, 14, tzinfo=UTC)
    with patch(
        "custom_components.legrand_energy.contract_service.dt_util.now",
        return_value=now,
    ) as clock:
        original = await service.async_get("a")
        assert original is not None
        assert service.fresh
        assert service.response_status == "valid"
        assert "seasons" in service.contract_fields
        assert "private_unknown_field" not in service.contract_fields
        assert await service.async_get("a") is original
        assert not service.fresh
        api.getcontracts.assert_awaited_once_with("a")
        clock.return_value += timedelta(hours=1)
        api.getcontracts.return_value = {"body": {"contracts": []}}
        assert await service.async_get("a") is original
        assert service.response_status == "incomplete"
        assert not service.fresh
        clock.return_value += timedelta(minutes=59)
        assert await service.async_get("a") is original
        assert api.getcontracts.await_count == 2
        clock.return_value += timedelta(minutes=1)
        api.getcontracts.return_value = payload(0.25)
        changed = await service.async_get("a")
        assert changed is not None
        assert changed.peak_price == 0.25
        assert service.fresh
        assert api.getcontracts.await_count == 3


def test_malformed_contract_body() -> None:
    assert parse_contract({"body": None}) is None
    assert parse_contract({"body": {"contracts": {}}}) is None


def test_history_spanning_contract_change_uses_only_native_evidence() -> None:
    now = datetime(2026, 12, 14, 12, tzinfo=UTC)
    before = EnergyPoint(
        now - timedelta(hours=2),
        1000,
        price=0.21,
        peak_energy=700,
        off_peak_energy=300,
        tariff="HC",
    )
    after = EnergyPoint(
        now + timedelta(hours=1),
        1000,
        price=0.18,
        peak_energy=0,
        off_peak_energy=1000,
    )
    points = [before, after]
    engine = TariffEngine(make_contract())
    MeasurementProcessor.apply_tariffs(
        points=points, tariff_engine=engine, observed_change=now
    )
    assert before.tariff is None
    assert after.tariff is not None
    today = now.replace(hour=0)
    value = LegrandMeasurements(energy_today=2, cost_today=999)
    result = MeasurementProcessor.protect_contract_history(
        value, points, now, today, today, today, today
    )
    assert result.energy_today == 2
    assert result.energy_peak_today == 0.7
    assert result.energy_off_peak_today == 1.3
    assert result.cost_today == pytest.approx(0.39)
    assert result.cost_peak_today is None
    assert result.cost_year == pytest.approx(0.39)
    before.price = None
    before.peak_energy = None
    incomplete = MeasurementProcessor.protect_contract_history(
        value, points, now, today, today, today, today
    )
    assert incomplete.cost_today is None
    assert incomplete.energy_peak_today is None
    future = today + timedelta(days=1)
    assert (
        MeasurementProcessor.protect_contract_history(
            value, [], now, future, future, future, future
        )
        == value
    )


def test_base_contract_without_timetable() -> None:
    contract = make_contract()
    contract.tariff_option = "base"
    contract.zones = [TariffZone(0, 0.2, "base")]
    contract.timetable = []
    snapshot = contract_snapshot(contract)
    assert snapshot is not None
    assert off_peak_windows(snapshot) == [[]] * 7
    assert schedule_label(snapshot) == "—"
    state = TariffEngine(contract).state_at(datetime(2026, 12, 14, tzinfo=UTC))
    assert state.price == 0.2
    assert state.next_change is None
    contract.zones[0].price_type = "off_peak"
    assert contract_snapshot(contract) is None
    with pytest.raises(ValueError, match="timetable is empty"):
        TariffEngine(contract).state_at(datetime(2026, 12, 14, tzinfo=UTC))


def test_parser_rejects_malformed_values() -> None:
    for key, value in (
        ("power_threshold", True),
        ("power_threshold", float("nan")),
        ("tariff_option", []),
        ("zones", [{"id": 0, "price": "bad", "price_type": "peak"}]),
        ("timetable", [{"zone_id": 0, "m_offset": "bad"}]),
    ):
        raw = payload()
        raw["body"]["contracts"][0][key] = value
        assert parse_contract(raw) is None


@pytest.mark.asyncio
async def test_storage_restores_change_after_restart(hass, hass_storage) -> None:
    monitor = ContractMonitor(hass, "entry-a")
    await monitor.async_observe("home", make_contract())
    await monitor.async_observe("home", make_contract(0.25))
    record = monitor.reading("home")
    assert record is not None
    restarted = ContractMonitor(hass, "entry-a")
    restored = await restarted.async_restore("home")
    assert restored == make_contract(0.25)
    assert restarted.reading("home") == record
    assert "cached_contract" not in record
    assert "private-id" not in repr(record)
    assert restarted.boundary("home") == monitor.boundary("home")
    await restarted.async_observe("home", make_contract(0.25))
    assert restarted.reading("home") == record
    other = ContractMonitor(hass, "entry-b")
    await other.async_observe("home", make_contract(0.25))
    assert other.reading("home")["change_id"] == "initial"


def test_history_accepts_native_single_zone_only_if_total_matches() -> None:
    now = datetime(2026, 12, 14, 12, tzinfo=UTC)
    point = EnergyPoint(now, 1000, price=0.2, peak_energy=1000, tariff="HP")
    MeasurementProcessor.apply_tariffs(
        points=[point], tariff_engine=None, observed_change=now
    )
    assert point.tariff is None
    start = now.replace(hour=0)
    value = LegrandMeasurements(energy_today=1)
    result = MeasurementProcessor.protect_contract_history(
        value, [point], now, start, start, start, start
    )
    assert result.energy_peak_today == 1
    assert result.energy_off_peak_today == 0
    point.peak_energy = 900
    point.price = float("nan")
    result = MeasurementProcessor.protect_contract_history(
        value, [point], now, start, start, start, start
    )
    assert result.energy_peak_today is None
    assert result.cost_today is None


def test_parse_explicit_base_price() -> None:
    raw = payload()
    row = raw["body"]["contracts"][0]
    row["tariff_option"] = "base"
    row["zones"] = [{"id": 0, "price": 0.2, "price_type": "base"}]
    row["timetable"] = []
    contract = parse_contract(raw)
    assert contract is not None
    assert contract.peak_price == 0.2
    assert contract.off_peak_price is None


@pytest.mark.parametrize(
    ("month", "day", "hour", "fold"),
    [(3, 29, 1, 0), (3, 29, 3, 0), (10, 25, 2, 0), (10, 25, 2, 1)],
)
def test_weekly_schedule_remains_local_across_clock_changes(
    month, day, hour, fold
) -> None:
    zone = ZoneInfo("Europe/Paris")
    when = datetime(2026, month, day, hour, 30, tzinfo=zone, fold=fold)
    contract = make_contract()
    with patch("homeassistant.util.dt.DEFAULT_TIME_ZONE", zone):
        state = TariffEngine(contract).state_at(when)
    assert state.is_off_peak
    assert state.next_change == when.replace(hour=5, minute=34, fold=0)
