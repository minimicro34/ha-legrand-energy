"""Regression tests for the observed 60.052 kWh catch-up."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.legrand_energy.helpers.catch_up import catch_up_timestamp
from custom_components.legrand_energy.helpers.energy_series import EnergyPoint
from custom_components.legrand_energy.models import FluidType, LegrandModule
from custom_components.legrand_energy.models.contract import Contract

START = datetime(2026, 12, 11, 9, 27, 30, tzinfo=UTC)


def contract():
    return Contract(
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


def point(index, energy):
    return EnergyPoint(
        timestamp=START + timedelta(minutes=30 * index),
        energy=energy,
        interval_seconds=1800,
    )


def fixture():
    modules = {
        f"meter#{index}": LegrandModule(
            id=f"meter#{index}", name="Circuit", type="NLE", bridge="meter"
        )
        for index in range(6)
    }
    points = {
        "meter#0": [point(0, 172), point(1, 269), point(2, 293)],
        "meter#1": [point(0, 167), point(1, 151), point(2, 117)],
        "meter#5": [point(0, 0), point(1, 0), point(2, 60052)],
    }
    for index in (2, 3, 4):
        points[f"meter#{index}"] = [point(i, 0) for i in range(3)]
    return modules, points


def test_detect_real_catch_up_without_changing_energy():
    modules, points = fixture()
    now = START + timedelta(minutes=65)
    result = catch_up_timestamp(modules["meter#5"], modules, points, contract(), now)
    assert result == point(2, 0).timestamp
    assert points["meter#5"][-1].energy == 60052
    points["meter#5"].append(point(3, 507))
    result = catch_up_timestamp(
        modules["meter#5"], modules, points, contract(), now + timedelta(minutes=30)
    )
    assert result is None


@pytest.mark.parametrize(
    "case",
    ["normal", "missing", "idle", "gap", "no_contract", "unknown_unit", "other_meter"],
)
def test_incomplete_or_plausible_evidence_does_not_suppress(case):
    modules, points = fixture()
    selected_contract = contract()
    if case == "normal":
        points["meter#5"][-1].energy = 3000
    elif case == "missing":
        points["meter#4"].pop(0)
    elif case == "idle":
        points["meter#0"][0].energy = 0
        points["meter#1"][0].energy = 0
    elif case == "gap":
        points["meter#5"][0].timestamp -= timedelta(minutes=5)
    elif case == "no_contract":
        selected_contract = None
    elif case == "unknown_unit":
        selected_contract.power_unit = "unknown"
    elif case == "other_meter":
        modules["meter#0"] = replace(modules["meter#0"], bridge="other")
        modules["meter#1"] = replace(modules["meter#1"], bridge="other")
    result = catch_up_timestamp(
        modules["meter#5"],
        modules,
        points,
        selected_contract,
        START + timedelta(minutes=65),
    )
    assert result is None


def test_non_total_and_non_electric_modules_unaffected():
    modules, points = fixture()
    now = START + timedelta(minutes=65)
    result = catch_up_timestamp(modules["meter#0"], modules, points, contract(), now)
    assert result is None
    modules["meter#5"] = replace(modules["meter#5"], fluid_type=FluidType.WATER)
    result = catch_up_timestamp(modules["meter#5"], modules, points, contract(), now)
    assert result is None


@pytest.mark.parametrize(
    "case",
    ["no_points", "long_interval", "no_circuits", "one_previous", "negative", "nan"],
)
def test_catch_up_rejects_invalid_or_incomplete_interval_data(case):
    modules, points = fixture()
    if case == "no_points":
        points["meter#5"] = []
    elif case == "long_interval":
        points["meter#5"][-1].interval_seconds = 7200
    elif case == "no_circuits":
        modules = {"meter#5": modules["meter#5"]}
    elif case == "one_previous":
        points["meter#5"].pop(0)
    elif case == "negative":
        points["meter#0"][0].energy = -1
    elif case == "nan":
        points["meter#0"][0].energy = float("nan")
    result = catch_up_timestamp(
        modules["meter#5"], modules, points, contract(), START + timedelta(minutes=65)
    )
    assert result is None


def test_catch_up_handles_contract_in_va():
    modules, points = fixture()
    selected_contract = contract()
    selected_contract.power_unit = "VA"
    selected_contract.power_threshold = 6000
    result = catch_up_timestamp(
        modules["meter#5"],
        modules,
        points,
        selected_contract,
        START + timedelta(minutes=65),
    )
    assert result == point(2, 0).timestamp
