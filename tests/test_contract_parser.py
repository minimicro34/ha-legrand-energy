"""Tests for contract parser."""

from custom_components.legrand_energy.contract_parser import parse_contract


def test_parse_contract() -> None:
    data = {
        "body": {
            "contracts": [
                {
                    "id": "contract1",
                    "type": "electricity",
                    "tariff": "custom",
                    "tariff_option": "peak_and_off_peak",
                    "contract_power_unit": "kVA",
                    "power_threshold": 6,
                    "zones": [
                        {"id": 0, "price": 0.2159, "price_type": "peak"},
                        {"id": 1, "price": 0.1438, "price_type": "off_peak"},
                    ],
                    "timetable": [
                        {"zone_id": 0, "m_offset": 0},
                        {"zone_id": 1, "m_offset": 1320},
                    ],
                }
            ]
        }
    }

    contract = parse_contract(data)

    assert contract is not None
    assert contract.type == "electricity"
    assert contract.tariff == "custom"
    assert contract.tariff_option == "peak_and_off_peak"
    assert contract.power_threshold == 6
    assert contract.power_unit == "kVA"
    assert contract.peak_price == 0.2159
    assert contract.off_peak_price == 0.1438


def test_incomplete_contract_does_not_block_setup() -> None:
    data = {
        "body": {
            "contracts": [
                {
                    "type": "electricity",
                    "selected": True,
                    "power_threshold": 12,
                    "contract_power_unit": "kVA",
                    "version": 2,
                },
            ]
        }
    }
    assert parse_contract(data) is None


def test_complete_contract_after_incomplete_schedule() -> None:
    complete = {
        "id": "contract-b",
        "type": "electricity",
        "selected": True,
        "tariff": "custom",
        "tariff_option": "peak_and_off_peak",
        "power_threshold": 12,
        "contract_power_unit": "kVA",
    }
    incomplete = {"type": "electricity", "selected": True}
    for contracts in ([incomplete, complete], [complete, incomplete]):
        contract = parse_contract({"body": {"contracts": contracts}})
        assert contract is not None
        assert contract.id == "contract-b"
    assert (
        parse_contract(
            {
                "body": {
                    "contracts": [
                        complete,
                        {**complete, "id": "other"},
                    ]
                }
            }
        )
        is None
    )


def test_empty_and_malformed_contracts() -> None:
    assert parse_contract({}) is None
    raw = {
        "id": "contract",
        "type": "electricity",
        "tariff": "custom",
        "tariff_option": "peak_and_off_peak",
        "power_threshold": 12,
        "contract_power_unit": "kVA",
        "zones": [{"id": 0}],
    }
    assert parse_contract({"body": {"contracts": [raw]}}) is None
    assert parse_contract({"body": {"contracts": [None]}}) is None
