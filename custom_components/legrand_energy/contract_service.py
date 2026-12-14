"""Electricity contract retrieval service."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from homeassistant.util import dt as dt_util

from .contract_monitor import contract_snapshot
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
        self.fresh = False
        self.last_checked: datetime | None = None
        self.response_status = "unknown"
        self.contract_fields: tuple[str, ...] = ()

    def restore_cached_contract(self, contract: Contract | None) -> None:
        """Seed the cache without marking it fresh or postponing the first refresh."""
        if contract is not None and contract_snapshot(self._contract) is None:
            self._contract = contract

    async def async_get(self, home_id: str) -> Contract | None:
        """Return the cached contract and refresh it once per hour."""
        self.fresh = False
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
            self.response_status = "error"
            raise

        except LegrandPrivateApiError as err:
            self.response_status = "error"
            delay = self._backoff.record_failure(dt_util.now())
            _LOGGER.warning(
                "Electricity contract update failed; keeping cached data, "
                "retrying in %s: %s",
                delay,
                err,
            )
            return self._contract

        contract = parse_contract(raw)
        # Only expose bounded, explicitly allowed field names; never raw values.
        body = raw.get("body")
        rows = body.get("contracts", []) if isinstance(body, dict) else []
        allowed_fields = {
            "zones",
            "timetable",
            "season",
            "seasons",
            "calendar",
            "calendars",
            "valid_from",
            "valid_until",
            "effective_date",
            "start_date",
            "end_date",
            "version",
            "selected",
        }
        self.contract_fields = (
            tuple(
                sorted(
                    {
                        key
                        for row in rows
                        if isinstance(row, dict) and row.get("type") == "electricity"
                        for key in row
                        if key in allowed_fields
                    }
                )
            )
            if isinstance(rows, list)
            else ()
        )
        self.last_checked = dt_util.now()
        self.fresh = contract_snapshot(contract) is not None
        self.response_status = "valid" if self.fresh else "incomplete"
        if not self.fresh and contract_snapshot(self._contract) is not None:
            # HTTP success with incomplete data retains the original hourly cadence.
            contract = self._contract
        elif (
            contract is not None
            and isinstance(contract, Contract)
            and contract.zones
            and contract.timetable
            and not self.fresh
        ):
            # A malformed nonempty schedule must not drive tariff calculations.
            contract = None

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
