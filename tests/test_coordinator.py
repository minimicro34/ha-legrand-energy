"""Tests for the Legrand Energy coordinator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.legrand_energy.api import (
    LegrandEnergyApiError,
    LegrandEnergyAuthenticationError,
)
from custom_components.legrand_energy.coordinator import LegrandEnergyCoordinator
from custom_components.legrand_energy.models import (
    LegrandEnergyData,
    LegrandMeasurements,
    LegrandModule,
    LegrandProjections,
)
from custom_components.legrand_energy.models.contract import (
    Contract,
    TariffPeriod,
    TariffZone,
)
from custom_components.legrand_energy.private_api import (
    LegrandPrivateApiAuthenticationError,
    LegrandPrivateApiError,
    LegrandPrivateApiRateLimitError,
)
from custom_components.legrand_energy.tariff_engine import TariffState


def _coordinator(hass, *, private: bool = True) -> LegrandEnergyCoordinator:
    entry = MagicMock()
    entry.entry_id = "entry-id"
    entry.domain = "legrand_energy"
    entry.title = "Legrand EcoMeter"
    api = MagicMock()
    api.homestatus = AsyncMock(return_value={})
    api.get_first_home_id.return_value = None
    private_api = MagicMock() if private else None
    return LegrandEnergyCoordinator(hass, entry, api, private_api)


@pytest.mark.asyncio
async def test_update_without_private_api(hass) -> None:
    coordinator = _coordinator(hass, private=False)
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    coordinator._module_service.async_get = AsyncMock(return_value={"main": module})
    coordinator.api.get_first_home_id.return_value = "home-id"

    data = await coordinator._async_update_data()

    assert data.modules == {"main": module}
    assert data.contract is None
    assert data.measurements is None


@pytest.mark.asyncio
async def test_update_with_contract_and_measurements(hass) -> None:
    coordinator = _coordinator(hass)
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    contract = Contract(
        id="contract",
        type="electricity",
        tariff="base",
        tariff_option="base",
        power_threshold=6000,
        power_unit="VA",
        peak_price=0.25,
        off_peak_price=0.18,
        zones=[],
        timetable=[],
    )
    measurements = LegrandMeasurements(energy_today=1.2)
    projections = LegrandProjections(energy_end_of_day=2.3)
    tariff = MagicMock(spec=TariffState)

    coordinator._module_service.async_get = AsyncMock(return_value={"main": module})
    coordinator.api.get_first_home_id.return_value = "home-id"
    coordinator._contract_service.async_get = AsyncMock(return_value=contract)
    coordinator._measurement_service.async_get_all = AsyncMock(
        return_value=(measurements, {"main": measurements}, {}, {}, projections)
    )

    with patch(
        "custom_components.legrand_energy.coordinator.TariffEngine.current_state",
        return_value=tariff,
    ):
        data = await coordinator._async_update_data()

    assert data.contract is contract
    assert data.tariff is tariff
    assert data.measurements is measurements
    assert data.measurements_by_module["main"] is measurements
    assert data.projections is projections


@pytest.mark.asyncio
async def test_invalid_tariff_keeps_update_running(hass) -> None:
    coordinator = _coordinator(hass)
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    contract = Contract(
        id="contract",
        type="electricity",
        tariff="base",
        tariff_option="base",
        power_threshold=6000,
        power_unit="VA",
        peak_price=0.25,
        off_peak_price=0.18,
        zones=[],
        timetable=[],
    )
    coordinator._module_service.async_get = AsyncMock(return_value={"main": module})
    coordinator.api.get_first_home_id.return_value = "home-id"
    coordinator._contract_service.async_get = AsyncMock(return_value=contract)
    coordinator._measurement_service.async_get_all = AsyncMock(
        return_value=(None, {}, {}, {}, None)
    )

    with patch(
        "custom_components.legrand_energy.coordinator.TariffEngine.current_state",
        side_effect=ValueError("bad tariff"),
    ):
        data = await coordinator._async_update_data()

    assert data.tariff is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (LegrandPrivateApiRateLimitError("rate"), "rate limit"),
        (LegrandPrivateApiAuthenticationError("auth"), "Private Netatmo"),
        (LegrandEnergyApiError("api"), "Unable to update"),
    ],
)
async def test_update_errors_without_previous_data(hass, error, expected) -> None:
    coordinator = _coordinator(hass)
    coordinator._module_service.async_get = AsyncMock(side_effect=error)

    with pytest.raises(UpdateFailed, match=expected):
        await coordinator._async_update_data()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        LegrandPrivateApiRateLimitError("rate"),
        LegrandPrivateApiAuthenticationError("auth"),
    ],
)
async def test_private_errors_keep_previous_data(hass, error) -> None:
    coordinator = _coordinator(hass)
    previous = LegrandEnergyData(modules={})
    coordinator.data = previous
    coordinator._module_service.async_get = AsyncMock(side_effect=error)

    assert await coordinator._async_update_data() is previous


@pytest.mark.asyncio
async def test_oauth_error_requests_reauthentication(hass) -> None:
    coordinator = _coordinator(hass)
    coordinator._module_service.async_get = AsyncMock(
        side_effect=LegrandEnergyAuthenticationError("expired")
    )

    with pytest.raises(ConfigEntryAuthFailed, match="OAuth authentication expired"):
        await coordinator._async_update_data()


@pytest.mark.asyncio
async def test_homestatus_diagnostic_without_private_api(hass, caplog) -> None:
    coordinator = _coordinator(hass, private=False)
    await coordinator.async_debug_homestatus()
    assert "Private Home + Control API is unavailable" in caplog.text
    coordinator.api.homestatus.assert_not_awaited()


@pytest.mark.asyncio
async def test_homestatus_diagnostic_without_home(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    coordinator.api.get_first_home_id.return_value = None
    coordinator.private_api.homestatus = AsyncMock()
    await coordinator.async_debug_homestatus()
    coordinator.private_api.homestatus.assert_not_awaited()
    assert "no home found" in caplog.text
    coordinator.api.homestatus.assert_not_awaited()


@pytest.mark.asyncio
async def test_homestatus_diagnostic_summarizes_nested_fields(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    coordinator.api.get_first_home_id.return_value = "home-1"
    coordinator.private_api.homestatus = AsyncMock(
        return_value={
            "modules": [{"type": "NLE", "power": 120, "details": {"current": 3.5}}],
            "energy": [1, 2],
        }
    )
    await coordinator.async_debug_homestatus()
    coordinator.private_api.homestatus.assert_awaited_once_with("home-1")
    assert "root.modules[].power: int" in caplog.text
    assert "root.modules[].details.current: float" in caplog.text
    assert "root.energy: list" in caplog.text
    assert "NLE" not in caplog.text
    assert "3.5" not in caplog.text


@pytest.mark.asyncio
async def test_tariff_diagnostic_without_contract(hass, caplog) -> None:
    coordinator = _coordinator(hass, private=False)
    await coordinator.async_debug_tariff_fields()
    assert "contract=unavailable" in caplog.text


@pytest.mark.asyncio
async def test_native_price_diagnostic_without_private_data(hass, caplog) -> None:
    coordinator = _coordinator(hass, private=False)
    await coordinator.async_debug_native_price_fields()
    assert "private API/data unavailable" in caplog.text


@pytest.mark.asyncio
async def test_native_price_diagnostic_without_home_or_module(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    coordinator.data = LegrandEnergyData(modules={})
    coordinator.api.get_first_home_id.return_value = "home-1"
    coordinator.private_api.get_home_measure = AsyncMock()
    await coordinator.async_debug_native_price_fields()
    coordinator.private_api.get_home_measure.assert_not_awaited()
    assert "home/total module unavailable" in caplog.text


def test_cached_energy_history_without_service_or_data(hass) -> None:
    coordinator = _coordinator(hass, private=False)
    start = datetime(2026, 11, 5, tzinfo=UTC)
    end = datetime(2026, 11, 6, tzinfo=UTC)
    assert coordinator.cached_energy_history(start=start, end=end) == []
    coordinator = _coordinator(hass)
    coordinator.data = LegrandEnergyData(modules={})
    assert coordinator.cached_energy_history(start=start, end=end) == []


@pytest.mark.asyncio
async def test_tariff_diagnostic_logs_midnight_samples(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    contract = Contract(
        id="contract",
        type="electricity",
        tariff="base",
        tariff_option="base",
        power_threshold=6000,
        power_unit="VA",
        peak_price=0.25,
        off_peak_price=0.18,
        zones=[],
        timetable=[],
    )
    coordinator.data = LegrandEnergyData(modules={}, contract=contract)
    state = MagicMock(spec=TariffState)
    state.zone_id = "hp"
    state.zone_name = "Peak"
    state.is_off_peak = False
    state.price = 0.25
    state.next_change = None

    with patch(
        "custom_components.legrand_energy.coordinator.TariffEngine.state_at",
        return_value=state,
    ) as state_at:
        await coordinator.async_debug_tariff_fields()

    assert state_at.call_count == 5
    assert "sample=previous_day_2359" in caplog.text
    assert "sample=next_day_0000" in caplog.text
    assert "zone_id=hp" in caplog.text


@pytest.mark.asyncio
async def test_tariff_diagnostic_handles_invalid_sample(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    contract = Contract(
        id="contract",
        type="electricity",
        tariff="base",
        tariff_option="base",
        power_threshold=6000,
        power_unit="VA",
        peak_price=0.25,
        off_peak_price=0.18,
        zones=[],
        timetable=[],
    )
    coordinator.data = LegrandEnergyData(modules={}, contract=contract)

    with patch(
        "custom_components.legrand_energy.coordinator.TariffEngine.state_at",
        side_effect=ValueError("invalid timetable"),
    ) as state_at:
        await coordinator.async_debug_tariff_fields()

    assert state_at.call_count == 5
    assert "error=invalid timetable" in caplog.text


@pytest.mark.asyncio
async def test_native_price_diagnostic_handles_measure_failure(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    module = LegrandModule(id="main#5", name="Total", type="NLE", bridge="bridge-1")
    coordinator.data = LegrandEnergyData(modules={module.id: module})
    coordinator.api.get_first_home_id.return_value = "home-1"
    coordinator.private_api.get_home_measure = AsyncMock(
        side_effect=RuntimeError("temporary outage")
    )

    await coordinator.async_debug_native_price_fields()

    assert coordinator.private_api.get_home_measure.await_count == 1
    assert "gethomemeasure failed (RuntimeError)" in caplog.text


@pytest.mark.asyncio
async def test_native_price_diagnostic_handles_missing_modules(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    module = LegrandModule(id="main#5", name="Total", type="NLE", bridge="bridge-1")
    coordinator.data = LegrandEnergyData(modules={module.id: module})
    coordinator.api.get_first_home_id.return_value = "home-1"
    coordinator.private_api.get_home_measure = AsyncMock(
        return_value={"body": {"home": {}}}
    )

    await coordinator.async_debug_native_price_fields()

    assert coordinator.private_api.get_home_measure.await_count == 1
    assert "response_modules=missing" in caplog.text


@pytest.mark.asyncio
async def test_native_price_diagnostic_skips_malformed_measurements(
    hass, caplog
) -> None:
    coordinator = _coordinator(hass)
    module = LegrandModule(id="main#5", name="Total", type="NLE", bridge="bridge-1")
    coordinator.data = LegrandEnergyData(modules={module.id: module})
    coordinator.api.get_first_home_id.return_value = "home-1"
    coordinator.private_api.get_home_measure = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "modules": [
                        None,
                        {"id": "other", "measures": []},
                        {"id": module.id},
                        {
                            "id": module.id,
                            "measures": [
                                None,
                                {"beg_time": "invalid", "step_time": 300, "value": []},
                                {"beg_time": 0, "step_time": 300, "value": [None]},
                            ],
                        },
                    ]
                }
            }
        }
    )

    await coordinator.async_debug_native_price_fields()

    request = coordinator.private_api.get_home_measure.await_args.kwargs
    assert request["home"]["modules"][0]["bridge"] == "bridge-1"
    assert request["scale"] == "5min"
    assert "response_modules=4" in caplog.text
    assert "measures=missing" in caplog.text
    assert "invalid measure structure" in caplog.text
    assert "no non-null price values in 1 rows" in caplog.text


@pytest.mark.asyncio
async def test_private_auth_warning_reports_update_interval(hass, caplog) -> None:
    """Report a concise reason and the configured coordinator interval."""
    coordinator = _coordinator(hass)
    coordinator.update_interval = timedelta(seconds=45)
    previous = LegrandEnergyData(modules={})
    coordinator.data = previous
    coordinator._module_service.async_get = AsyncMock(
        side_effect=LegrandPrivateApiAuthenticationError(
            "Unable to refresh private Netatmo authentication: "
            "Netatmo checklogin did not return a new access token"
        )
    )

    assert await coordinator._async_update_data() is previous
    assert "checklogin: no access token" in caplog.text
    assert "next scheduled update in ~45s" in caplog.text
    assert "Unable to refresh private Netatmo authentication" not in caplog.text


@pytest.mark.asyncio
async def test_multiple_homes_use_independent_services(hass) -> None:
    coordinator = _coordinator(hass)
    modules = {
        "a": LegrandModule(id="a", name="A", type="NLE", home_id="home-a"),
        "b": LegrandModule(id="b", name="B", type="NLE", home_id="home-b"),
    }
    coordinator._module_service.async_get = AsyncMock(return_value=modules)
    for home_id, module_id, energy in (
        ("home-a", "a", 1.0),
        ("home-b", "b", 9.0),
    ):
        contract_service, measurement_service = coordinator._services_for_home(home_id)
        contract_service.async_get = AsyncMock(return_value=None)
        value = LegrandMeasurements(energy_today=energy)
        measurement_service.async_get_all = AsyncMock(
            return_value=(value, {module_id: value}, {}, {}, None)
        )

    data = await coordinator._async_update_data()

    assert set(data.homes) == {"home-a", "home-b"}
    assert data.measurements is None
    assert data.measurements_by_module["a"].energy_today == 1.0
    assert data.measurements_by_module["b"].energy_today == 9.0
    for home_id, module_id in (("home-a", "a"), ("home-b", "b")):
        contract_service, measurement_service = coordinator._services_for_home(home_id)
        contract_service.async_get.assert_awaited_once_with(home_id)
        assert measurement_service.async_get_all.call_args.kwargs["modules"] == {
            module_id: modules[module_id]
        }
    coordinator.api.get_first_home_id.assert_not_called()


def test_history_isolated_by_meter_and_home(hass) -> None:
    coordinator = _coordinator(hass)
    modules = {
        "a": LegrandModule(id="a", name="A", type="NLE", home_id="home-a"),
        "b": LegrandModule(id="b", name="B", type="NLE", home_id="home-b"),
        "a#5": LegrandModule(
            id="a#5", name="Total", type="NLE", bridge="a", home_id="home-a"
        ),
        "b#5": LegrandModule(
            id="b#5", name="Total", type="NLE", bridge="b", home_id="home-b"
        ),
    }
    coordinator.data = LegrandEnergyData(
        modules=modules,
        homes={
            "home-a": LegrandEnergyData(modules={}),
            "home-b": LegrandEnergyData(modules={}),
        },
    )
    start = datetime(2026, 11, 5, tzinfo=UTC)
    end = start + timedelta(days=1)
    assert coordinator.cached_energy_history(start=start, end=end) == []
    assert (
        coordinator.cached_energy_history(start=start, end=end, module_id="unknown")
        == []
    )
    assert coordinator.cached_energy_history(start=start, end=end, module_id="b") == []
    _, service_a = coordinator._services_for_home("home-a")
    _, service_b = coordinator._services_for_home("home-b")
    service_a.cached_energy_history = MagicMock(return_value=[{"energy_kwh": 1.0}])
    service_b.cached_energy_history = MagicMock(return_value=[{"energy_kwh": 9.0}])
    assert coordinator.cached_energy_history(start=start, end=end, module_id="b") == [
        {"energy_kwh": 9.0}
    ]
    service_b.cached_energy_history.assert_called_once_with("b#5", start=start, end=end)
    service_a.cached_energy_history.assert_not_called()


@pytest.mark.asyncio
async def test_home_discovery_without_private_api(hass) -> None:
    coordinator = _coordinator(hass, private=False)
    module = LegrandModule(id="a", name="A", type="NLE", home_id="home-a")
    coordinator._module_service.async_get = AsyncMock(return_value={"a": module})

    data = await coordinator._async_update_data()

    assert data.homes["home-a"].modules == {"a": module}
    assert data.measurements is None
    assert not coordinator._home_services


def test_multiple_meters_in_same_home_have_distinct_totals() -> None:
    modules = {
        "a": LegrandModule(id="a", name="A", type="NLE", home_id="home"),
        "b": LegrandModule(id="b", name="B", type="NLE", home_id="home"),
        "a#5": LegrandModule(
            id="a#5", name="Total", type="NLE", bridge="a", home_id="home"
        ),
        "b#5": LegrandModule(
            id="b#5", name="Total", type="NLE", bridge="b", home_id="home"
        ),
    }
    value_a = LegrandMeasurements(energy_today=1.0)
    value_b = LegrandMeasurements(energy_today=9.0)
    home = LegrandEnergyData(
        modules=modules,
        measurements=value_a,
        measurements_by_module={"a#5": value_a, "b#5": value_b},
    )
    data = LegrandEnergyData(modules=modules, homes={"home": home})
    assert data.for_module(modules["a"]) is home
    assert data.for_module(modules["b"]).measurements is value_b
    assert data.for_module(modules["b#5"]).measurements is value_b
    assert data.for_module(None) is data
    unknown = LegrandModule(id="c", name="C", type="NLE", home_id="unknown")
    assert data.for_module(unknown).measurements is None


@pytest.mark.asyncio
async def test_diagnostics_use_meter_home_not_first_home(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    homes = {}
    modules = {}
    for letter in ("a", "b"):
        module = LegrandModule(
            id=f"{letter}#5",
            name="Total",
            type="NLE",
            bridge=letter,
            home_id=f"home-{letter}",
        )
        modules[module.id] = module
        homes[f"home-{letter}"] = LegrandEnergyData(modules={module.id: module})
    coordinator.data = LegrandEnergyData(modules=modules, homes=homes)
    coordinator.api.get_first_home_id.return_value = "wrong-home"
    coordinator.private_api.homestatus = AsyncMock(return_value={})
    coordinator.private_api.get_home_measure = AsyncMock(return_value={})

    await coordinator.async_debug_homestatus()
    await coordinator.async_debug_native_price_fields()
    await coordinator.async_debug_tariff_fields()

    assert [
        call.args[0] for call in coordinator.private_api.homestatus.await_args_list
    ] == ["home-a", "home-b"]
    requests = coordinator.private_api.get_home_measure.await_args_list
    assert [
        (call.kwargs["home"]["id"], call.kwargs["home"]["modules"][0]["id"])
        for call in requests
    ] == [("home-a", "a#5"), ("home-b", "b#5")]
    assert caplog.text.count("contract=unavailable") == 2
    coordinator.api.get_first_home_id.assert_not_called()


@pytest.mark.asyncio
async def test_history_diagnostic_preserves_raw_intervals(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    module = LegrandModule(
        id="private#5", name="Total", type="NLE", bridge="private", home_id="home"
    )
    coordinator.data = LegrandEnergyData(modules={module.id: module})
    coordinator.private_api.get_electricity_measures = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "modules": [
                        {
                            "id": module.id,
                            "measures": [
                                {
                                    "beg_time": 1796980000,
                                    "step_time": 1800,
                                    "value": [[60052, None, 60052, 0]],
                                }
                            ],
                        }
                    ]
                }
            }
        }
    )
    start = datetime(2026, 12, 11, tzinfo=UTC)
    end = start + timedelta(hours=4)
    previous = coordinator.data
    await coordinator.async_debug_history(start, end)
    coordinator.private_api.get_electricity_measures.assert_awaited_once_with(
        "home", [("private#5", "private")], int(start.timestamp()), int(end.timestamp())
    )
    assert "step=1800" in caplog.text
    assert "60052.0, None, 60052.0, 0.0" in caplog.text
    assert "private#5" not in caplog.text
    assert coordinator.data is previous
    with pytest.raises(ValueError, match="at most one day"):
        await coordinator.async_debug_history(start, start + timedelta(days=2))
    assert coordinator.private_api.get_electricity_measures.await_count == 1


@pytest.mark.asyncio
async def test_history_diagnostic_without_private_api_or_data(hass) -> None:
    start = datetime(2026, 12, 11, tzinfo=UTC)
    end = start + timedelta(hours=1)
    coordinator = _coordinator(hass, private=False)
    with pytest.raises(ValueError, match="Private measurement API unavailable"):
        await coordinator.async_debug_history(start, end)
    coordinator = _coordinator(hass)
    coordinator.data = None
    with pytest.raises(ValueError, match="Private measurement API unavailable"):
        await coordinator.async_debug_history(start, end)
    coordinator.private_api.get_electricity_measures.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [0, 2])
async def test_history_diagnostic_rejects_ambiguous_meters(hass, count) -> None:
    coordinator = _coordinator(hass)
    modules = {
        f"meter{i}#5": LegrandModule(
            id=f"meter{i}#5",
            name="Total",
            type="NLE",
            bridge=f"meter{i}",
            home_id=f"home{i}",
        )
        for i in range(count)
    }
    coordinator.data = LegrandEnergyData(modules=modules)
    start = datetime(2026, 12, 11, tzinfo=UTC)
    with pytest.raises(ValueError, match="exactly one EcoMeter"):
        await coordinator.async_debug_history(start, start + timedelta(hours=1))
    coordinator.private_api.get_electricity_measures.assert_not_called()


@pytest.mark.asyncio
async def test_history_diagnostic_without_home(hass) -> None:
    coordinator = _coordinator(hass)
    total = LegrandModule(id="meter#5", name="Total", type="NLE", bridge="meter")
    coordinator.data = LegrandEnergyData(modules={total.id: total})
    coordinator.api.get_first_home_id.return_value = None
    start = datetime(2026, 12, 11, tzinfo=UTC)
    with pytest.raises(ValueError, match="Diagnostic home unavailable"):
        await coordinator.async_debug_history(start, start + timedelta(hours=1))
    coordinator.private_api.get_electricity_measures.assert_not_called()


@pytest.mark.asyncio
async def test_history_diagnostic_batches_all_six_electric_channels(
    hass, caplog
) -> None:
    coordinator = _coordinator(hass)
    modules = {
        f"meter#{i}": LegrandModule(
            id=f"meter#{i}",
            name=f"Channel {i}",
            type="NLE",
            bridge="meter",
            home_id="home",
        )
        for i in range(9)
    }
    coordinator.data = LegrandEnergyData(modules=modules)
    coordinator.private_api.get_electricity_measures = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "modules": [
                        {"id": "foreign#5", "measures": [{"value": [[99999]]}]},
                        {
                            "id": "meter#4",
                            "measures": [
                                {"beg_time": None, "step_time": 1800, "value": [[9]]},
                                {
                                    "beg_time": 1796980000,
                                    "step_time": 1800,
                                    "value": [[0], [None]],
                                },
                            ],
                        },
                    ]
                }
            }
        }
    )
    start = datetime(2026, 12, 11, tzinfo=UTC)
    end = start + timedelta(days=1)
    await coordinator.async_debug_history(start, end)
    coordinator.private_api.get_electricity_measures.assert_awaited_once_with(
        "home",
        [(f"meter#{i}", "meter") for i in range(6)],
        int(start.timestamp()),
        int(end.timestamp()),
    )
    assert "circuit=4" in caplog.text
    assert "rows=[[0.0], [None]]" in caplog.text
    assert "99999" not in caplog.text
    assert "foreign#5" not in caplog.text
    assert "meter#4" not in caplog.text
    assert caplog.text.count("Legrand history probe:") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("state", [True, False, None])
async def test_homestatus_private_only(hass, caplog, state) -> None:
    coordinator = _coordinator(hass)
    coordinator.api.get_first_home_id.return_value = "secret-home"
    coordinator.private_api.homestatus = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "id": "secret-home",
                    "modules": [
                        {
                            "type": "NLE",
                            "id": "secret-meter",
                            "tic_link_state": state,
                            "tic_version": -1,
                            "timestamp": 1797162516,
                        }
                    ],
                }
            }
        }
    )

    await coordinator.async_debug_homestatus()

    coordinator.private_api.homestatus.assert_awaited_once_with("secret-home")
    coordinator.api.homestatus.assert_not_awaited()
    assert "source=private home=1 meters=" in caplog.text
    assert f"'tic_link_state': {state}" in caplog.text
    assert "'tic_version': -1" in caplog.text
    assert "'timestamp': 1797162516" in caplog.text
    assert "secret-home" not in caplog.text
    assert "secret-meter" not in caplog.text


@pytest.mark.asyncio
async def test_homestatus_private_failure_does_not_skip_other_homes(
    hass, caplog
) -> None:
    coordinator = _coordinator(hass)
    coordinator.data = LegrandEnergyData(
        modules={},
        homes={
            "home-a": LegrandEnergyData(modules={}),
            "home-b": LegrandEnergyData(modules={}),
        },
    )
    coordinator.private_api.homestatus = AsyncMock(
        side_effect=[LegrandPrivateApiError("secret-error"), {}]
    )

    await coordinator.async_debug_homestatus()

    assert [
        call.args[0] for call in coordinator.private_api.homestatus.await_args_list
    ] == ["home-a", "home-b"]
    coordinator.api.homestatus.assert_not_awaited()
    assert "homestatus private probe failed: home=1" in caplog.text
    assert "source=private home=2 meters=" in caplog.text
    assert "secret-error" not in caplog.text


@pytest.mark.asyncio
async def test_homestatus_rejects_mismatched_response_home(hass, caplog) -> None:
    coordinator = _coordinator(hass)
    coordinator.api.get_first_home_id.return_value = "home-1"
    coordinator.private_api.homestatus = AsyncMock(
        return_value={"body": {"home": {"id": "secret-other-home", "modules": []}}}
    )

    await coordinator.async_debug_homestatus()

    coordinator.api.homestatus.assert_not_awaited()
    assert "response home mismatch: source=private home=1" in caplog.text
    assert "secret-other-home" not in caplog.text
    assert "source=private home=1 meters=" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
async def test_coordinator_updates_cached_tic_with_energy(hass, legacy) -> None:
    coordinator = _coordinator(hass)
    now = datetime(2026, 12, 13, 12, tzinfo=UTC)
    module = LegrandModule(
        id="main", name="EcoMeter", type="NLE", home_id=None if legacy else "home"
    )
    modules = {module.id: module}
    coordinator._module_service.async_get = AsyncMock(return_value=modules)
    coordinator.api.get_first_home_id.return_value = "home" if legacy else None
    if legacy:
        contracts = coordinator._contract_service
        measurements = coordinator._measurement_service
    else:
        contracts, measurements = coordinator._services_for_home("home")
    contracts.async_get = AsyncMock(return_value=None)
    value = LegrandMeasurements(energy_today=2.5)
    measurements.async_get_all = AsyncMock(
        return_value=(value, {"main": value}, {}, {}, None)
    )
    coordinator.private_api.homestatus = AsyncMock(
        return_value={
            "body": {
                "home": {
                    "id": "home",
                    "modules": [
                        {
                            "id": "main",
                            "type": "NLE",
                            "tic_link_state": True,
                            "timestamp": int(now.timestamp()),
                        }
                    ],
                }
            }
        }
    )
    assert coordinator.tic_reading(module).status == "unknown"
    coordinator.enable_tic_monitor()

    with patch(
        "custom_components.legrand_energy.tic_monitor.dt_util.utcnow",
        return_value=now,
    ):
        coordinator.data = await coordinator._async_update_data()
        assert coordinator.data.measurements.energy_today == 2.5
        assert coordinator.tic_reading(module).status == "connected"
        assert coordinator.tic_reading(module).checked_at == now
        assert coordinator.tic_reading(None).status == "unknown"
        coordinator.data = await coordinator._async_update_data()

    coordinator.private_api.homestatus.assert_awaited_once_with("home")
    coordinator.api.homestatus.assert_not_awaited()
    assert measurements.async_get_all.await_count == 2


def test_tic_monitor_without_private_session_or_home(hass) -> None:
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    coordinator = _coordinator(hass, private=False)
    coordinator.enable_tic_monitor()
    assert coordinator.tic_reading(module).status == "unknown"

    coordinator = _coordinator(hass)
    coordinator.enable_tic_monitor()
    assert coordinator.tic_reading(module).status == "unknown"
    coordinator.api.homestatus.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
async def test_contract_observation_uses_existing_refresh(hass, legacy) -> None:
    coordinator = _coordinator(hass)
    module = LegrandModule(
        id="main", name="EcoMeter", type="NLE", home_id=None if legacy else "home"
    )
    coordinator._module_service.async_get = AsyncMock(return_value={"main": module})
    coordinator.api.get_first_home_id.return_value = "home" if legacy else None
    if legacy:
        contracts = coordinator._contract_service
        measurements = coordinator._measurement_service
    else:
        contracts, measurements = coordinator._services_for_home("home")
    measurements.async_get_all = AsyncMock(return_value=(None, {}, {}, {}, None))
    contract = Contract(
        id="private-id",
        type="electricity",
        tariff="custom",
        tariff_option="base",
        power_threshold=6,
        power_unit="kVA",
        peak_price=0.2,
        off_peak_price=None,
        zones=[TariffZone(0, 0.2, "peak")],
        timetable=[TariffPeriod(0, 0)],
    )
    contracts.async_get = AsyncMock(return_value=contract)
    contracts.fresh = True
    contracts.response_status = "valid"
    coordinator.data = await coordinator._async_update_data()
    first = coordinator.contract_reading(module)
    assert first["change_id"] == "initial"
    assert coordinator.contract_reading(None) is None
    assert measurements.contract_boundary is None
    contracts.fresh = False
    contract.power_threshold = 9
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.contract_reading(module) == first
    contracts.fresh = True
    coordinator.data = await coordinator._async_update_data()
    changed = coordinator.contract_reading(module)
    assert changed["previous"]["power"] == 6
    assert changed["current"]["power"] == 9
    assert measurements.contract_boundary is not None
    assert contracts.async_get.await_count == 3
    assert measurements.async_get_all.await_count == 3



@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("incomplete", [False, True])
async def test_contract_restored_before_first_refresh(
    hass, hass_storage, legacy, incomplete
) -> None:
    first = _coordinator(hass)
    contract = Contract(
        id="private-id",
        type="electricity",
        tariff="custom",
        tariff_option="base",
        power_threshold=6,
        power_unit="kVA",
        peak_price=0.2,
        off_peak_price=None,
        zones=[TariffZone(0, 0.2, "peak")],
        timetable=[TariffPeriod(0, 0)],
    )
    await first._contract_monitor.async_observe("home", contract)
    contract.power_threshold = 9
    await first._contract_monitor.async_observe("home", contract)
    record = first._contract_monitor.reading("home")
    boundary = first._contract_monitor.boundary("home")
    assert boundary is not None

    coordinator = _coordinator(hass)
    module = LegrandModule(
        id="main", name="EcoMeter", type="NLE", home_id=None if legacy else "home"
    )
    coordinator._module_service.async_get = AsyncMock(return_value={"main": module})
    coordinator.api.get_first_home_id.return_value = "home" if legacy else None
    if legacy:
        measurements = coordinator._measurement_service
    else:
        _, measurements = coordinator._services_for_home("home")
    value = LegrandMeasurements(energy_today=2.5)
    measurements.async_get_all = AsyncMock(
        return_value=(value, {"main": value}, {}, {}, None)
    )
    if incomplete:
        coordinator.private_api.getcontracts = AsyncMock(
            return_value={"body": {"contracts": []}}
        )
    else:
        coordinator.private_api.getcontracts = AsyncMock(
            side_effect=LegrandPrivateApiError("temporary failure")
        )
    coordinator.data = await coordinator._async_update_data()

    assert coordinator.data.contract == contract
    assert coordinator.data.measurements.energy_today == 2.5
    assert measurements.contract_boundary == boundary
    restored = coordinator.contract_reading(module)
    assert restored["change_id"] == record["change_id"]
    assert restored["response_status"] == ("incomplete" if incomplete else "error")
    assert "cached_contract" not in restored
    assert "private-id" not in repr(restored)
    coordinator.private_api.getcontracts.assert_awaited_once_with("home")
    assert measurements.async_get_all.await_args.kwargs["contract"] == contract
