"""Tests for Legrand Energy entities and platforms."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.helpers.device_registry import DeviceInfo

from custom_components.legrand_energy.binary_sensor import (
    LegrandBinarySensor,
    LegrandTicBinarySensor,
)
from custom_components.legrand_energy.binary_sensor import (
    async_setup_entry as async_setup_binary_sensors,
)
from custom_components.legrand_energy.button import (
    LegrandRefreshButton,
)
from custom_components.legrand_energy.button import (
    async_setup_entry as async_setup_buttons,
)
from custom_components.legrand_energy.entity import LegrandEntity, get_main_module_id
from custom_components.legrand_energy.models import (
    FluidType,
    LegrandEnergyData,
    LegrandMeasurements,
    LegrandModule,
)
from custom_components.legrand_energy.models.contract import (
    Contract,
    TariffPeriod,
    TariffZone,
)
from custom_components.legrand_energy.sensor import (
    GLOBAL_SENSOR_DESCRIPTIONS,
    MODULE_SENSOR_DESCRIPTIONS,
    LegrandSensor,
)
from custom_components.legrand_energy.sensor import (
    async_setup_entry as async_setup_sensors,
)
from custom_components.legrand_energy.tariff_engine import TariffState
from custom_components.legrand_energy.tic_monitor import TicReading


def _coordinator(hass, modules, *, tariff=None, measurements=None, by_module=None):
    coordinator = MagicMock()
    coordinator.hass = hass
    coordinator.config_entry.entry_id = "entry-id"
    coordinator.last_update_success = True
    coordinator.data = LegrandEnergyData(
        modules=modules,
        tariff=tariff,
        measurements=measurements,
        measurements_by_module=by_module or {},
    )
    return coordinator


def test_get_main_module_id_prefers_unsuffixed(hass) -> None:
    modules = {
        "main": LegrandModule(id="main", name="EcoMeter", type="NLE"),
        "main#0": LegrandModule(
            id="main#0",
            name="Circuit",
            type="NLE",
            bridge="main",
        ),
    }
    assert get_main_module_id(_coordinator(hass, modules)) == "main"


def test_get_main_module_id_fallback_and_none(hass) -> None:
    modules = {
        "bridge#physical": LegrandModule(
            id="bridge#physical",
            name="EcoMeter",
            type="NLE",
        ),
        "child": LegrandModule(
            id="child",
            name="Circuit",
            type="NLPC",
            bridge="bridge#physical",
        ),
    }
    assert get_main_module_id(_coordinator(hass, modules)) == "bridge#physical"
    assert get_main_module_id(_coordinator(hass, {})) is None


def test_entity_device_info_and_availability(hass) -> None:
    modules = {
        "main": LegrandModule(id="main", name="EcoMeter", type="NLE"),
        "main#0": LegrandModule(
            id="main#0",
            name="Circuit 1",
            type="NLE",
            bridge="main",
        ),
    }
    coordinator = _coordinator(hass, modules)

    registry = MagicMock()
    registry.async_get_device_by_identifier.return_value.id = "parent-device-id"
    with patch(
        "custom_components.legrand_energy.entity.dr.async_get",
        return_value=registry,
    ):
        main = LegrandEntity(coordinator, "main")
        child = LegrandEntity(coordinator, "main#0")

    assert main.device_info.model == "EcoMeter"
    assert main.device_info.via_device_id is DeviceInfo().via_device_id
    assert child.device_info.model == "EcoMeter Circuit"
    assert child.device_info.via_device_id == "parent-device-id"
    assert child.module == modules["main#0"]
    assert child.available is True

    coordinator.data = LegrandEnergyData(modules={"main": modules["main"]})
    assert child.module is None
    assert child.available is False


@pytest.mark.asyncio
async def test_button_setup_and_press(hass) -> None:
    modules = {"main:1": LegrandModule(id="main:1", name="EcoMeter", type="NLE")}
    coordinator = _coordinator(hass, modules)
    coordinator.async_request_refresh = AsyncMock()
    entry = SimpleNamespace(runtime_data=coordinator)
    added = []

    await async_setup_buttons(hass, entry, added.extend)

    assert len(added) == 1
    button = added[0]
    assert isinstance(button, LegrandRefreshButton)
    assert button.unique_id == "legrand_energy_main_1_refresh"

    await button.async_press()
    coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_button_setup_without_main_module(hass) -> None:
    coordinator = _coordinator(hass, {})
    entry = SimpleNamespace(runtime_data=coordinator)
    added = []

    await async_setup_buttons(hass, entry, added.extend)

    assert added == []


@pytest.mark.asyncio
async def test_binary_sensor_setup_and_state(hass) -> None:
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    tariff = MagicMock(spec=TariffState)
    tariff.is_off_peak = True
    coordinator = _coordinator(hass, {"main": module}, tariff=tariff)
    entry = SimpleNamespace(runtime_data=coordinator)
    added = []

    await async_setup_binary_sensors(
        hass, entry, lambda entities: added.extend(entities)
    )

    assert len(added) == 2
    entity = added[0]
    assert isinstance(added[1], LegrandTicBinarySensor)
    assert isinstance(entity, LegrandBinarySensor)
    assert entity.unique_id == "main_off_peak"
    assert entity.available is True
    assert entity.is_on is True

    coordinator.data = LegrandEnergyData(modules={"main": module})
    assert entity.available is False
    assert entity.is_on is None


@pytest.mark.asyncio
async def test_binary_sensor_setup_removes_obsolete_entities(hass) -> None:
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    coordinator = _coordinator(hass, {"main": module})
    entry = SimpleNamespace(runtime_data=coordinator)
    registry = MagicMock()
    registry.async_get_entity_id.side_effect = ["binary_sensor.old_peak", None]

    with patch(
        "custom_components.legrand_energy.binary_sensor.er.async_get",
        return_value=registry,
    ):
        await async_setup_binary_sensors(hass, entry, lambda entities: list(entities))

    registry.async_remove.assert_called_once_with("binary_sensor.old_peak")


@pytest.mark.asyncio
async def test_sensor_setup_and_values(hass) -> None:
    main = LegrandModule(id="main", name="EcoMeter", type="NLE")
    circuit = LegrandModule(
        id="main#0",
        name="Circuit 1",
        type="NLE",
        bridge="main",
        fluid_type=FluidType.ELECTRICITY,
    )
    global_measurements = LegrandMeasurements(energy_today=3.2)
    module_measurements = LegrandMeasurements(energy_today=1.1)
    coordinator = _coordinator(
        hass,
        {"main": main, "main#0": circuit},
        measurements=global_measurements,
        by_module={"main#0": module_measurements},
    )
    entry = SimpleNamespace(runtime_data=coordinator)
    added = []

    await async_setup_sensors(hass, entry, added.extend)

    assert len(added) == len(GLOBAL_SENSOR_DESCRIPTIONS) + len(
        MODULE_SENSOR_DESCRIPTIONS
    )

    global_sensor = next(
        entity for entity in added if entity.unique_id == "main_energy_today"
    )
    module_sensor = next(
        entity for entity in added if entity.unique_id == "main#0_circuit_energy_today"
    )

    assert isinstance(global_sensor, LegrandSensor)
    assert global_sensor.native_value == 3.2
    assert global_sensor.available is True
    assert module_sensor.native_value == 1.1
    assert module_sensor.available is True
    assert module_sensor.device_info.via_device_id is DeviceInfo().via_device_id

    coordinator.data = LegrandEnergyData(
        modules={"main": main, "main#0": circuit},
        measurements=LegrandMeasurements(),
        measurements_by_module={"main#0": LegrandMeasurements()},
    )
    assert global_sensor.available is False
    assert module_sensor.available is False


def test_sensor_optional_attributes(hass) -> None:
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    coordinator = _coordinator(
        hass,
        {"main": module},
        measurements=LegrandMeasurements(energy_today=1.0),
    )
    description = GLOBAL_SENSOR_DESCRIPTIONS[0]
    sensor = LegrandSensor(coordinator, "main", description)

    assert sensor.extra_state_attributes is None
    assert sensor.last_reset is not None


def test_child_entity_without_registered_parent_does_not_fail(hass) -> None:
    """An absent parent must not abort initial sensor creation."""
    modules = {
        "main": LegrandModule(id="main", name="EcoMeter", type="NLE"),
        "main#0": LegrandModule(id="main#0", name="Circuit", type="NLE", bridge="main"),
    }
    coordinator = _coordinator(hass, modules)
    registry = MagicMock()
    registry.async_get_device_by_identifier.return_value = None
    with patch(
        "custom_components.legrand_energy.entity.dr.async_get",
        return_value=registry,
    ):
        child = LegrandEntity(coordinator, "main#0")
    assert child.device_info.via_device_id is DeviceInfo().via_device_id
    assert child.device_info.identifiers == {("legrand_energy", "main#0")}


@dataclass
class _DataclassDeviceInfo:
    identifiers: set[tuple[str, str]]
    manufacturer: str
    model: str
    name: str
    via_device_id: str | None = None


@pytest.mark.parametrize("device_info_factory", [dict, _DataclassDeviceInfo])
@pytest.mark.parametrize("parent_exists", [True, False])
def test_entity_device_info_compatibility(
    hass, device_info_factory, parent_exists
) -> None:
    """Preserve device topology with both DeviceInfo representations."""
    modules = {
        "main": LegrandModule(id="main", name="EcoMeter", type="NLE"),
        "main#0": LegrandModule(id="main#0", name="Circuit", type="NLE", bridge="main"),
    }
    coordinator = _coordinator(hass, modules)
    registry = MagicMock()
    registry.async_get_device_by_identifier.return_value = (
        SimpleNamespace(id="parent-device-id") if parent_exists else None
    )
    with (
        patch(
            "custom_components.legrand_energy.entity.DeviceInfo",
            device_info_factory,
        ),
        patch(
            "custom_components.legrand_energy.entity.dr.async_get",
            return_value=registry,
        ),
    ):
        main = LegrandEntity(coordinator, "main")
        child = LegrandEntity(coordinator, "main#0")

    registry.async_get_device_by_identifier.assert_called_once_with(
        ("legrand_energy", "main"), "entry-id"
    )
    expected_parent = "parent-device-id" if parent_exists else None
    if device_info_factory is dict:
        assert main.device_info["model"] == "EcoMeter"
        assert "via_device_id" not in main.device_info
        assert child.device_info["model"] == "EcoMeter Circuit"
        assert child.device_info["identifiers"] == {("legrand_energy", "main#0")}
        assert child.device_info.get("via_device_id") == expected_parent
    else:
        assert main.device_info.model == "EcoMeter"
        assert main.device_info.via_device_id is None
        assert child.device_info.model == "EcoMeter Circuit"
        assert child.device_info.identifiers == {("legrand_energy", "main#0")}
        assert child.device_info.via_device_id == expected_parent


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("connected", True),
        ("disconnected", False),
        ("not_detected", False),
        ("unknown", None),
    ],
)
def test_tic_binary_sensor_is_independent_of_tariff(hass, status, expected):
    module = LegrandModule(id="main", name="EcoMeter", type="NLE")
    coordinator = _coordinator(hass, {"main": module})
    coordinator.tic_reading.return_value = TicReading(status, None)
    sensor = LegrandTicBinarySensor(coordinator, "main")
    assert sensor.unique_id == "main_tic_link"
    assert sensor.available
    assert sensor.is_on is expected
    assert sensor.extra_state_attributes == {
        "tic_status": status,
        "last_checked": None,
    }
    coordinator.tic_reading.assert_called_with(module)


def test_contract_diagnostics_expose_only_selected_home(hass) -> None:
    module = LegrandModule(id="main", name="EcoMeter", type="NLE", home_id="home")
    coordinator = _coordinator(hass, {"main": module})
    descriptions = {desc.key: desc for desc in GLOBAL_SENSOR_DESCRIPTIONS}
    schedule = LegrandSensor(coordinator, "main", descriptions["off_peak_schedule"])
    revision = LegrandSensor(coordinator, "main", descriptions["contract_revision"])
    coordinator.contract_reading.return_value = None
    assert not schedule.available
    assert schedule.native_value is None
    assert schedule.extra_state_attributes is None
    assert not revision.available
    assert revision.native_value is None
    assert revision.extra_state_attributes is None
    contract = Contract(
        id="private-id",
        type="electricity",
        tariff="custom",
        tariff_option="peak_and_off_peak",
        power_threshold=6,
        power_unit="kVA",
        peak_price=0.2,
        off_peak_price=0.1,
        zones=[TariffZone(0, 0.2, "peak"), TariffZone(1, 0.1, "off_peak")],
        timetable=[
            TariffPeriod(zone, day * 1440 + minute)
            for day in range(7)
            for zone, minute in [(1, 0), (0, 480)]
        ],
    )
    coordinator.data = LegrandEnergyData(
        modules={"main": module},
        homes={"home": LegrandEnergyData(modules={"main": module}, contract=contract)},
    )
    record = {"change_id": "initial", "response_status": "valid"}
    coordinator.contract_reading.return_value = record
    assert schedule.available
    assert schedule.native_value == "00:00–08:00"
    assert (
        schedule.extra_state_attributes["off_peak_by_weekday"] == [["00:00–08:00"]] * 7
    )
    assert "private-id" not in repr(schedule.extra_state_attributes)
    assert revision.available
    assert revision.native_value == "initial"
    assert revision.extra_state_attributes == record
    coordinator.contract_reading.assert_called_with(module)
