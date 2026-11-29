"""Electricity contract retrieval service."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.util import dt as dt_util

from .contract_parser import parse_contract
from .helpers.retry_backoff import RetryBackoff
from .models.contract import Contract
from .private_api import (
    LegrandPrivateApi,
    LegrandPrivateApiAuthenticationError,
    LegrandPrivateApiError,
    LegrandPrivateApiRateLimitError,
)

_LOGGER = logging.getLogger(__name__)

_CACHE_DURATION = timedelta(hours=1)
_RETRY_DELAYS = tuple(timedelta(minutes=minutes) for minutes in (5, 15, 30, 60))


class ContractService:
    """Fetch and cache the electricity contract."""

    def __init__(self, private_api: LegrandPrivateApi) -> None:
        """Initialize the contract service."""
        self._private_api = private_api
        self._contract: Contract | None = None
        self._last_update: datetime | None = None
        self._backoff = RetryBackoff(_RETRY_DELAYS)

    async def async_get(self, home_id: str) -> Contract | None:
        """Return the cached contract and refresh it once per hour."""
        now = dt_util.now()

        cache_is_valid = (
            self._last_update is not None and now - self._last_update < _CACHE_DURATION
        )

        if cache_is_valid or not self._backoff.is_ready(now):
            return self._contract

        try:
            raw = await self._private_api.getcontracts(home_id)

        except (
            LegrandPrivateApiAuthenticationError,
            LegrandPrivateApiRateLimitError,
        ):
            raise

        except LegrandPrivateApiError as err:
            delay = self._backoff.record_failure(dt_util.now())
            _LOGGER.warning(
                "Electricity contract update failed; keeping cached data, "
                "retrying in %s: %s",
                delay,
                err,
            )
            return self._contract

        contract = parse_contract(raw)

        self._contract = contract
        self._last_update = dt_util.now()
        failures = self._backoff.reset()
        if failures:
            _LOGGER.info(
                "Electricity contract recovered after %d failed update(s); "
                "normal hourly refresh restored",
                failures,
            )

        return contract
