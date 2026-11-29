"""Tests for electricity contract caching and retry backoff."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.legrand_energy.contract_service import ContractService
from custom_components.legrand_energy.private_api import (
    LegrandPrivateApiAuthenticationError,
    LegrandPrivateApiError,
    LegrandPrivateApiRateLimitError,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [500, 501, 502, 503, 504, 507, 599])
async def test_contract_backoff_and_recovery(status: int, caplog) -> None:
    """Keep the last contract, cap retry delays and reset after success."""
    api = MagicMock()
    api.getcontracts = AsyncMock(return_value={})
    service = ContractService(api)
    now = datetime(2026, 11, 29, 8, tzinfo=UTC)
    with (
        patch("custom_components.legrand_energy.contract_service.dt_util.now") as clock,
        patch(
            "custom_components.legrand_energy.contract_service.parse_contract"
        ) as parse,
    ):
        clock.return_value = now
        contract = parse.return_value
        assert await service.async_get("home") is contract
        now += timedelta(hours=1)
        api.getcontracts.side_effect = LegrandPrivateApiError(f"HTTP status {status}")
        for count, minutes in enumerate((5, 15, 30, 60, 60), start=2):
            clock.return_value = now
            assert await service.async_get("home") is contract
            assert api.getcontracts.await_count == count
            clock.return_value = now + timedelta(minutes=minutes, seconds=-1)
            assert await service.async_get("home") is contract
            assert api.getcontracts.await_count == count
            now += timedelta(minutes=minutes)

        api.getcontracts.side_effect = None
        clock.return_value = now
        with caplog.at_level("INFO"):
            assert await service.async_get("home") is contract
        assert "recovered after 5 failed update(s)" in caplog.text
        assert api.getcontracts.await_count == 7

        clock.return_value = now + timedelta(minutes=59)
        assert await service.async_get("home") is contract
        assert api.getcontracts.await_count == 7

        clock.return_value = now + timedelta(hours=1)
        api.getcontracts.side_effect = LegrandPrivateApiError("network timeout")
        assert await service.async_get("home") is contract
        assert api.getcontracts.await_count == 8
        clock.return_value += timedelta(minutes=5)
        assert await service.async_get("home") is contract
        assert api.getcontracts.await_count == 9


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        LegrandPrivateApiAuthenticationError("auth"),
        LegrandPrivateApiRateLimitError("rate"),
    ],
)
async def test_contract_special_errors_propagate(error: Exception) -> None:
    """Leave authentication and rate limit handling to the coordinator."""
    api = MagicMock()
    api.getcontracts = AsyncMock(side_effect=error)
    service = ContractService(api)
    for _ in range(2):
        with pytest.raises(type(error)):
            await service.async_get("home")
    assert api.getcontracts.await_count == 2


@pytest.mark.asyncio
async def test_initial_contract_failure_without_cache() -> None:
    """Do not invent a contract when the initial request fails."""
    api = MagicMock()
    api.getcontracts = AsyncMock(side_effect=LegrandPrivateApiError("HTTP 503"))
    service = ContractService(api)
    assert await service.async_get("home") is None
    assert await service.async_get("home") is None
    api.getcontracts.assert_awaited_once()


@pytest.mark.asyncio
async def test_home_contract_backoffs_are_independent() -> None:
    api = MagicMock()
    api.getcontracts = AsyncMock(
        side_effect=[LegrandPrivateApiError("HTTP 503"), {}, {}]
    )
    service_a = ContractService(api)
    service_b = ContractService(api)
    now = datetime(2026, 11, 29, 8, tzinfo=UTC)
    with patch(
        "custom_components.legrand_energy.contract_service.dt_util.now"
    ) as clock:
        clock.return_value = now
        assert await service_a.async_get("home-a") is None
        assert await service_b.async_get("home-b") is None
        assert await service_a.async_get("home-a") is None
        assert api.getcontracts.await_count == 2
        clock.return_value = now + timedelta(minutes=5)
        assert await service_a.async_get("home-a") is None
        assert await service_b.async_get("home-b") is None
        assert api.getcontracts.await_count == 3
        assert [call.args[0] for call in api.getcontracts.await_args_list] == [
            "home-a",
            "home-b",
            "home-a",
        ]
