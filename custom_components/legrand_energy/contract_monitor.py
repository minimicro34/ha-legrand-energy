"""Persist validated electricity contract changes without extra cloud requests."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from math import isfinite
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .models.contract import Contract, TariffPeriod, TariffZone

_LOGGER = logging.getLogger(__name__)
WEEK_MINUTES = 10080
DAY_MINUTES = 1440


def _finite_number(value: object) -> bool:
    """Reject booleans and non-finite numeric fields."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _nonempty_string(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def contract_snapshot(contract: Contract | None) -> dict[str, Any] | None:
    """Return canonical public contract values only for a complete timetable."""
    if contract is None or (
        not _finite_number(contract.power_threshold)
        or contract.power_threshold <= 0
        or not _nonempty_string(contract.power_unit)
        or not _nonempty_string(contract.tariff)
        or not _nonempty_string(contract.tariff_option)
        or not contract.zones
    ):
        return None
    zones: dict[int, tuple[str, float]] = {}
    for zone in contract.zones:
        if (
            type(zone.id) is not int
            or zone.id in zones
            or not _nonempty_string(zone.price_type)
            or not _finite_number(zone.price)
        ):
            return None
        zones[zone.id] = (zone.price_type, float(zone.price))
    transitions: dict[int, tuple[str, float]] = {}
    for period in contract.timetable:
        if (
            type(period.minute_offset) is not int
            or not 0 <= period.minute_offset < WEEK_MINUTES
            or type(period.zone_id) is not int
            or period.zone_id not in zones
        ):
            return None
        value = zones[period.zone_id]
        if (
            period.minute_offset in transitions
            and transitions[period.minute_offset] != value
        ):
            return None
        transitions[period.minute_offset] = value
    if not transitions:
        # A base contract with one explicit non-HC price is unambiguous.
        # Do not infer a timetable for any other tariff option.
        if (
            contract.tariff_option != "base"
            or len(zones) != 1
            or next(iter(zones.values()))[0] not in {"base", "peak"}
        ):
            return None
        transitions[0] = next(iter(zones.values()))
    ordered = sorted(transitions.items())
    # Canonicalize redundant transitions and zone IDs; preserve the weekly wrap.
    effective = [
        [minute, value[0], value[1]]
        for index, (minute, value) in enumerate(ordered)
        if value != ordered[index - 1][1]
    ]
    if not effective:
        effective = [[0, ordered[0][1][0], ordered[0][1][1]]]
    types = {value[0] for value in zones.values()}
    if contract.tariff_option == "peak_and_off_peak" and (
        not {"peak", "off_peak"} <= types
        or not {"peak", "off_peak"} <= {value[0] for value in transitions.values()}
    ):
        return None
    return {
        "tariff": contract.tariff,
        "option": contract.tariff_option,
        "power": contract.power_threshold,
        "power_unit": contract.power_unit,
        "prices": [
            {"type": kind, "price": price}
            for kind, price in sorted(set(zones.values()))
        ],
        "timetable": effective,
    }


def off_peak_windows(snapshot: dict[str, Any]) -> list[list[str]]:
    """Return Monday-to-Sunday local wall-clock HC ranges, split at midnight."""
    transitions = snapshot["timetable"]
    result: list[list[str]] = []
    for day in range(7):
        start = day * DAY_MINUTES
        end = start + DAY_MINUTES
        boundaries = [start]
        boundaries.extend(row[0] for row in transitions if start < row[0] < end)
        boundaries.append(end)
        ranges: list[tuple[int, int]] = []
        for left, right in zip(boundaries, boundaries[1:], strict=False):
            active = next(
                (row for row in reversed(transitions) if row[0] <= left),
                transitions[-1],
            )
            if active[1] == "off_peak":
                if ranges and ranges[-1][1] == left:
                    ranges[-1] = (ranges[-1][0], right)
                else:
                    ranges.append((left, right))
        result.append(
            [
                f"{(left - start) // 60:02d}:{left % 60:02d}–"
                f"{(right - start) // 60:02d}:{right % 60:02d}"
                for left, right in ranges
            ]
        )
    return result


def schedule_label(snapshot: dict[str, Any]) -> str:
    """Return a short deterministic display label."""
    windows = off_peak_windows(snapshot)
    if all(day == windows[0] for day in windows):
        label = " · ".join(windows[0]) or "—"
        if len(label) <= 255:
            return label
    return "weekly"


class ContractMonitor:
    """Persist the latest complete contract and last observed change per home."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialize local storage."""
        self._hass = hass
        self._entry_id = entry_id
        self._records: dict[str, dict[str, Any]] = {}
        self._cached_contracts: dict[str, Contract] = {}
        self._loaded: set[str] = set()

    def _key(self, home_id: str) -> str:
        return sha256(home_id.encode()).hexdigest()[:24]

    def _store(self, home_id: str) -> Store[dict[str, Any]]:
        return Store(
            self._hass, 1, f"{DOMAIN}.{self._entry_id}.{self._key(home_id)}.contract"
        )

    async def async_restore(self, home_id: str) -> Contract | None:
        """Load the last observed contract before any private API request."""
        key = self._key(home_id)
        if key not in self._loaded:
            stored = await self._store(home_id).async_load()
            self._loaded.add(key)
            if isinstance(stored, dict) and isinstance(stored.get("current"), dict):
                record = {
                    name: value
                    for name, value in stored.items()
                    if name != "cached_contract"
                }
                self._records[key] = record
                raw = stored.get("cached_contract")
                if isinstance(raw, dict):
                    try:
                        contract = Contract(
                            **{
                                **raw,
                                "zones": [TariffZone(**zone) for zone in raw["zones"]],
                                "timetable": [
                                    TariffPeriod(**period)
                                    for period in raw["timetable"]
                                ],
                            }
                        )
                        if contract_snapshot(contract) == record["current"]:
                            self._cached_contracts[key] = contract
                    except (KeyError, TypeError, ValueError):
                        _LOGGER.warning("Unable to restore cached electricity contract")
        return self._cached_contracts.get(key)

    async def async_observe(self, home_id: str, contract: Contract | None) -> None:
        """Compare a fresh, complete response; cache/error responses never call this."""
        if contract is None:
            return
        snapshot = contract_snapshot(contract)
        if snapshot is None:
            return
        key = self._key(home_id)
        await self.async_restore(home_id)
        store = self._store(home_id)
        previous = self._records.get(key)
        if previous is not None and previous["current"] == snapshot:
            if key not in self._cached_contracts:
                await store.async_save(
                    {**previous, "cached_contract": asdict(contract)}
                )
                self._cached_contracts[key] = contract
            return
        record: dict[str, Any] = {
            "current": snapshot,
            "change_id": "initial",
            "previous": None,
            "observed_at": None,
        }
        if previous is not None:
            record.update(
                change_id=uuid4().hex,
                previous=previous["current"],
                observed_at=dt_util.utcnow().isoformat(),
                previous_off_peak=off_peak_windows(previous["current"]),
                current_off_peak=off_peak_windows(snapshot),
            )
        # Persist before exposing the revision or firing an event.
        await store.async_save({**record, "cached_contract": asdict(contract)})
        self._records[key] = record
        self._cached_contracts[key] = contract
        if previous is not None:
            _LOGGER.info("Electricity contract configuration changed")
            self._hass.bus.async_fire(
                f"{DOMAIN}_contract_changed",
                {
                    "config_entry_id": self._entry_id,
                    "home_key": key,
                    **record,
                },
            )

    def reading(self, home_id: str) -> dict[str, Any] | None:
        """Return the persisted record for this home."""
        return self._records.get(self._key(home_id))

    def boundary(self, home_id: str) -> datetime | None:
        """Return observation time, not an asserted effective date."""
        record = self.reading(home_id)
        if record is None or not isinstance(record.get("observed_at"), str):
            return None
        return dt_util.parse_datetime(record["observed_at"])
