"""Parser for electricity contracts."""

from __future__ import annotations

from math import isfinite
from typing import Any

from .models.contract import Contract, TariffPeriod, TariffZone


def parse_contract(data: dict[str, Any]) -> Contract | None:
    """Parse an unambiguous electricity contract, ignoring incomplete schedules."""
    body = data.get("body")
    if not isinstance(body, dict):
        return None
    contracts = body.get("contracts", [])

    if not isinstance(contracts, list) or not contracts:
        return None

    candidates = [
        raw
        for raw in contracts
        if isinstance(raw, dict)
        and raw.get("type") == "electricity"
        and all(
            raw.get(key) is not None
            for key in (
                "id",
                "tariff",
                "tariff_option",
                "power_threshold",
                "contract_power_unit",
            )
        )
    ]
    selected = [raw for raw in candidates if raw.get("selected") is True]
    candidates = selected or candidates
    if len(candidates) != 1:
        return None
    try:
        return _parse(candidates[0])
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
        return None


def _parse(raw: dict[str, Any]) -> Contract:
    """Parse one complete contract."""

    if (
        not all(
            isinstance(raw[key], str) and raw[key]
            for key in ("id", "tariff", "tariff_option", "contract_power_unit")
        )
        or not isinstance(raw["power_threshold"], (int, float))
        or isinstance(raw["power_threshold"], bool)
        or not isfinite(raw["power_threshold"])
        or raw["power_threshold"] <= 0
    ):
        raise ValueError("Invalid contract fields")

    peak_price = None
    off_peak_price = None

    zones: list[TariffZone] = []

    for zone in raw.get("zones", []):
        if (
            type(zone["id"]) is not int
            or not isinstance(zone["price"], (int, float))
            or isinstance(zone["price"], bool)
            or not isfinite(zone["price"])
            or not isinstance(zone["price_type"], str)
            or not zone["price_type"]
        ):
            raise ValueError("Invalid tariff zone")
        tariff_zone = TariffZone(
            id=zone["id"],
            price=zone["price"],
            price_type=zone["price_type"],
        )

        zones.append(tariff_zone)

        if tariff_zone.price_type == "peak" or (
            raw["tariff_option"] == "base" and tariff_zone.price_type == "base"
        ):
            peak_price = tariff_zone.price

        elif tariff_zone.price_type == "off_peak":
            off_peak_price = tariff_zone.price

    timetable: list[TariffPeriod] = []
    for item in raw.get("timetable", []):
        if (
            type(item["zone_id"]) is not int
            or type(item["m_offset"]) is not int
            or not 0 <= item["m_offset"] < 10080
        ):
            raise ValueError("Invalid tariff transition")
        timetable.append(
            TariffPeriod(zone_id=item["zone_id"], minute_offset=item["m_offset"])
        )

    return Contract(
        id=raw["id"],
        type=raw["type"],
        tariff=raw["tariff"],
        tariff_option=raw["tariff_option"],
        power_threshold=raw["power_threshold"],
        power_unit=raw["contract_power_unit"],
        peak_price=peak_price,
        off_peak_price=off_peak_price,
        zones=zones,
        timetable=timetable,
    )
