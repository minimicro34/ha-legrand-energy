"""Tests for on-demand measurement diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import ServiceValidationError

from custom_components.legrand_energy import _async_register_history_service
from custom_components.legrand_energy.const import DOMAIN
from custom_components.legrand_energy.helpers.measurement_diagnostics import (
    numeric_row,
    status_structure,
    tic_status,
)


@pytest.mark.asyncio
async def test_history_action_converts_dates_to_utc(hass) -> None:
    coordinator = MagicMock()
    coordinator.async_debug_history = AsyncMock()
    _async_register_history_service(hass, coordinator)

    await hass.services.async_call(
        DOMAIN,
        "debug_history",
        {
            "start": "2026-12-11T10:00:00+01:00",
            "end": "2026-12-11T14:00:00+01:00",
        },
        blocking=True,
    )

    coordinator.async_debug_history.assert_awaited_once_with(
        datetime(2026, 12, 11, 9, tzinfo=UTC),
        datetime(2026, 12, 11, 13, tzinfo=UTC),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data",
    [
        {},
        {"start": "invalid", "end": "2026-12-11T14:00:00+01:00"},
        {"start": "2026-12-11T10:00:00+01:00"},
    ],
)
async def test_history_action_rejects_invalid_dates(hass, data) -> None:
    coordinator = MagicMock()
    coordinator.async_debug_history = AsyncMock()
    _async_register_history_service(hass, coordinator)

    with pytest.raises(ServiceValidationError, match="Invalid diagnostic dates"):
        await hass.services.async_call(DOMAIN, "debug_history", data, blocking=True)

    coordinator.async_debug_history.assert_not_awaited()


@pytest.mark.asyncio
async def test_history_action_reports_coordinator_validation(hass) -> None:
    coordinator = MagicMock()
    coordinator.async_debug_history = AsyncMock(
        side_effect=ValueError("Diagnostic requires exactly one EcoMeter")
    )
    _async_register_history_service(hass, coordinator)

    with pytest.raises(ServiceValidationError, match="exactly one EcoMeter"):
        await hass.services.async_call(
            DOMAIN,
            "debug_history",
            {
                "start": "2026-12-11T10:00:00+01:00",
                "end": "2026-12-11T14:00:00+01:00",
            },
            blocking=True,
        )


def test_status_structure_redacts_identifiers_and_values() -> None:
    result = status_structure(
        {
            "modules": [{"id": "secret-id", "token": "secret-token"}],
            "00:11:22:33:44:55": {"power": 10},
            "private@example.com": "secret-email",
        }
    )
    assert "root.modules[].id: str" in result
    assert "root.<redacted>.power: int" in result
    assert "root.<redacted>: str" in result
    assert not any(
        secret in path
        for path in result
        for secret in ("secret-", "00:11:22:33:44:55", "private@example.com")
    )


def test_status_structure_limits_nested_payload() -> None:
    payload = {}
    node = payload
    for _ in range(20):
        child = {}
        node["nested"] = child
        node = child
    assert len(status_structure(payload)) == 13
    assert len(status_structure({f"field_{i}": i for i in range(300)})) == 200


def test_numeric_row_preserves_missing_and_zero_values() -> None:
    assert numeric_row([0, None, True, float("inf"), float("nan"), "secret", 12]) == [
        0.0,
        None,
        None,
        None,
        None,
        None,
        12.0,
    ]
    assert numeric_row([1, 2, 3, 4, 5, 6, 7, 8]) == [
        1.0,
        2.0,
        3.0,
        4.0,
        5.0,
        6.0,
        7.0,
    ]
    assert numeric_row("not a row") == []


@pytest.mark.parametrize(
    "payload",
    [None, {}, {"body": []}, {"body": {"home": {}}}, {"body": {"home": []}}],
)
def test_tic_status_without_modules(payload) -> None:
    assert tic_status(payload) == []


def test_tic_status_preserves_false_and_filters_circuits() -> None:
    payload = {
        "body": {
            "home": {
                "modules": [
                    {
                        "type": "NLE",
                        "id": "secret-meter",
                        "tic_link_state": False,
                        "tic_version": 2,
                        "timestamp": 1797161250,
                    },
                    {"type": "NLE", "bridge": "secret-meter", "tic_link_state": True},
                    {"type": "other", "tic_link_state": True},
                    {
                        "type": "NLE",
                        "tic_link_state": True,
                        "tic_version": 0,
                        "timestamp": 1797161300,
                    },
                    {"type": "NLE", "tic_link_state": "false", "tic_version": True},
                ]
            }
        }
    }
    assert tic_status(payload) == [
        {
            "meter": 1,
            "tic_link_state": False,
            "tic_version": 2,
            "timestamp": 1797161250,
        },
        {
            "meter": 2,
            "tic_link_state": True,
            "tic_version": 0,
            "timestamp": 1797161300,
        },
        {
            "meter": 3,
            "tic_link_state": None,
            "tic_version": None,
            "timestamp": None,
        },
    ]
