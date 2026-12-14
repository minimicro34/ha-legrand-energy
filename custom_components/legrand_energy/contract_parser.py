"""Parser for electricity contracts."""

from __future__ import annotations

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
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _parse(raw: dict[str, Any]) -> Contract:
    """Parse one complete contract."""

    peak_price = None
    off_peak_price = None

    zones: list[TariffZone] = []

    for zone in raw.get("zones", []):
        tariff_zone = TariffZone(
            id=zone["id"],
            price=zone["price"],
            price_type=zone["price_type"],
        )

        zones.append(tariff_zone)

        if tariff_zone.price_type == "peak":
            peak_price = tariff_zone.price

        elif tariff_zone.price_type == "off_peak":
            off_peak_price = tariff_zone.price

    timetable = [
        TariffPeriod(
            zone_id=item["zone_id"],
            minute_offset=item["m_offset"],
        )
        for item in raw.get("timetable", [])
    ]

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
