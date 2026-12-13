"""Conservative, home-scoped monitoring of the private TIC status."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .models import LegrandModule
from .private_api import (
    LegrandPrivateApi,
    LegrandPrivateApiError,
    LegrandPrivateApiRateLimitError,
)

_LOGGER = logging.getLogger(__name__)

POLL_INTERVAL = timedelta(minutes=5)
ERROR_INTERVAL = timedelta(minutes=15)
RATE_LIMIT_INTERVAL = timedelta(hours=1)
MAX_SAMPLE_AGE = timedelta(minutes=15)


@dataclass(frozen=True)
class TicReading:
    """Snapshot of the cached TIC diagnostic."""

    status: str
    checked_at: datetime | None


@dataclass
class TicState:
    """Track only distinct, fresh observations of a previously working link."""

    armed: bool = False
    active: bool = False
    last_timestamp: int | None = None
    reported: bool | None = None
    checked_at: datetime | None = None

    def reading(self, now: datetime) -> TicReading:
        """Never display stale or missing status as a confirmed link state."""
        status = "unknown"
        if (
            self.reported is not None
            and self.last_timestamp is not None
            and -60
            <= now.timestamp() - self.last_timestamp
            <= MAX_SAMPLE_AGE.total_seconds()
        ):
            if self.reported:
                status = "connected"
            elif self.armed:
                status = "disconnected"
            else:
                status = "not_detected"
        return TicReading(status, self.checked_at)

    def observe(self, state: object, timestamp: object, now: datetime) -> bool | None:
        """Return True to open a repair, False to clear it, or None."""
        self.checked_at = now
        if (
            not isinstance(state, bool)
            or type(timestamp) is not int
            or not -60 <= now.timestamp() - timestamp <= MAX_SAMPLE_AGE.total_seconds()
        ):
            self.reported = None
            return None
        if self.last_timestamp is not None and timestamp <= self.last_timestamp:
            if timestamp != self.last_timestamp or state != self.reported:
                self.reported = None
            return None
        self.last_timestamp = timestamp
        self.reported = state

        if state:
            self.armed = True
            if self.active:
                self.active = False
                return False
            return None

        if self.armed and not self.active:
            self.active = True
            return True
        return None


class TicMonitor:
    """Poll at most once per home per five minutes, independently of energy."""

    def __init__(
        self, hass: HomeAssistant, entry_id: str, api: LegrandPrivateApi
    ) -> None:
        self._hass = hass
        self._entry_id = entry_id
        self._api = api
        self._next_poll: dict[str, datetime] = {}
        self._blocked_until: datetime | None = None
        self._states: dict[tuple[str, str], TicState] = {}

    def reading(self, home_id: str, meter_id: str) -> TicReading:
        """Read the cached status without making an API request."""
        state = self._states.get((home_id, meter_id))
        return state.reading(dt_util.utcnow()) if state else TicReading("unknown", None)

    def _mark_unknown(self, home_id: str, now: datetime) -> None:
        for (known_home, _), state in self._states.items():
            if known_home == home_id:
                state.reported = None
                state.checked_at = now

    def _issue_id(self, home_id: str, meter_id: str) -> str:
        digest = sha256(f"{home_id}:{meter_id}".encode()).hexdigest()[:24]
        return f"tic_link_{self._entry_id}_{digest}"

    async def async_poll(self, home_id: str, modules: dict[str, LegrandModule]) -> None:
        """Observe known physical EcoMeters without changing measurement data."""
        meters = {
            module.id: module
            for module in modules.values()
            if module.type == "NLE"
            and module.bridge is None
            and module.home_id in (None, home_id)
        }
        if not meters:
            return
        now = dt_util.utcnow()
        if self._blocked_until is not None and now < self._blocked_until:
            return
        next_poll = self._next_poll.get(home_id)
        if next_poll is not None and now < next_poll:
            return

        self._next_poll[home_id] = now + POLL_INTERVAL
        try:
            payload = await self._api.homestatus(home_id)
        except LegrandPrivateApiError as err:
            self._mark_unknown(home_id, now)
            if isinstance(err, LegrandPrivateApiRateLimitError):
                self._blocked_until = now + RATE_LIMIT_INTERVAL
            else:
                self._next_poll[home_id] = now + ERROR_INTERVAL
            _LOGGER.debug("TIC status unavailable: %s", type(err).__name__)
            return

        now = dt_util.utcnow()
        self._next_poll[home_id] = now + POLL_INTERVAL
        self._observe_home(home_id, meters, payload, now)

    def _observe_home(
        self,
        home_id: str,
        meters: dict[str, LegrandModule],
        payload: dict[str, Any],
        now: datetime,
    ) -> None:
        body = payload.get("body")
        home = body.get("home") if isinstance(body, dict) else None
        if not isinstance(home, dict) or home.get("id") != home_id:
            self._mark_unknown(home_id, now)
            return
        items = home.get("modules")
        if not isinstance(items, list):
            self._mark_unknown(home_id, now)
            return

        reported = {
            item["id"]: item
            for item in items
            if isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and item.get("type") == "NLE"
            and not item.get("bridge")
        }
        for meter_id in meters:
            key = (home_id, meter_id)
            issue_id = self._issue_id(home_id, meter_id)
            if key not in self._states:
                active = ir.async_get(self._hass).async_get_issue(DOMAIN, issue_id)
                self._states[key] = TicState(
                    armed=active is not None, active=active is not None
                )
            state = self._states[key]
            item = reported.get(meter_id, {})
            transition = state.observe(
                item.get("tic_link_state"), item.get("timestamp"), now
            )
            if transition is True:
                ir.async_create_issue(
                    self._hass,
                    DOMAIN,
                    issue_id,
                    config_entry_id=self._entry_id,
                    is_fixable=False,
                    is_persistent=True,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="tic_link_lost",
                    translation_placeholders={"meter": meters[meter_id].name},
                )
                _LOGGER.warning("EcoMeter TIC link reports a loss")
            elif transition is False:
                ir.async_delete_issue(self._hass, DOMAIN, issue_id)
                _LOGGER.info("EcoMeter TIC link reports recovery")
