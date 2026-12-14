"""Validate and execute the optional blueprint with HA's native schema."""

from pathlib import Path

import pytest
from homeassistant.components.automation.config import (
    AUTOMATION_BLUEPRINT_SCHEMA,
    PLATFORM_SCHEMA,
)
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.helpers.script import Script
from homeassistant.util.yaml import load_yaml_dict

BLUEPRINT_PATH = (
    Path(__file__).parents[1] / "docs" / "blueprints" / "contract_monitoring.yaml"
)


def automation_config(*, persistent: bool, mobile: bool, language: str) -> dict:
    """Substitute real blueprint inputs and validate the automation."""
    blueprint = Blueprint(
        load_yaml_dict(
            BLUEPRINT_PATH.with_name("contract_monitoring_fr.yaml")
            if language == "fr"
            else BLUEPRINT_PATH
        ),
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
        expected_domain="automation",
    )
    inputs = BlueprintInputs(
        blueprint,
        {
            "alias": "Contract monitoring test",
            "use_blueprint": {
                "path": "legrand_energy/contract_monitoring.yaml",
                "input": {
                    "revision_sensor": "sensor.contract_revision",
                    "last_notification": "input_text.contract_notification",
                    "persistent_notification": persistent,
                    "mobile_notifications": mobile,
                    "notification_actions": [
                        {
                            "action": "notify.test_phone",
                            "data": {
                                "title": "{{ contract_title }}",
                                "message": "{{ contract_message }}",
                            },
                        }
                    ],
                },
            },
        },
    )
    inputs.validate()
    return PLATFORM_SCHEMA(inputs.async_substitute())


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "fr"])
@pytest.mark.parametrize(
    ("persistent", "mobile"),
    [(True, True), (True, False), (False, True), (False, False)],
)
async def test_blueprint_notification_and_acknowledgment(
    hass, persistent, mobile, language
) -> None:
    """Ignore initial state; send selected actions once per persisted change."""
    received = []

    async def persistent_handler(call):
        received.append(("ha", dict(call.data)))

    async def mobile_handler(call):
        received.append(("mobile", dict(call.data)))

    async def acknowledge(call):
        hass.states.async_set("input_text.contract_notification", call.data["value"])

    hass.services.async_register(
        "persistent_notification", "create", persistent_handler
    )
    hass.services.async_register("notify", "test_phone", mobile_handler)
    hass.services.async_register("input_text", "set_value", acknowledge)
    hass.states.async_set("input_text.contract_notification", "initial")
    hass.states.async_set("sensor.contract_revision", "initial")
    script = Script(
        hass,
        automation_config(persistent=persistent, mobile=mobile, language=language)[
            "actions"
        ],
        "Contract monitoring test",
        "automation",
    )
    await script.async_run()
    assert received == []

    hass.states.async_set(
        "sensor.contract_revision",
        "change-1",
        {
            "previous": {
                "power": 6,
                "prices": [{"type": "off_peak", "price": 0.1438}],
                "timetable": [],
            },
            "current": {
                "power": 9,
                "prices": [{"type": "off_peak", "price": 0.152}],
                "timetable": [[30, "off_peak", 0.152]],
            },
            "previous_off_peak": [["00:04–05:34"]] * 7,
            "current_off_peak": [["00:30–06:00"]] * 7,
        },
    )
    await script.async_run()
    assert [kind for kind, _data in received] == (
        (["ha"] if persistent else []) + (["mobile"] if mobile else [])
    )
    if language == "fr":
        assert all(
            "Puissance souscrite : 6" in data["message"]
            and "0,1438 €/kWh" in data["message"]
            and "0,152 €/kWh" in data["message"]
            and "Lundi" in data["message"]
            and "Modification du contrat électrique" in data["title"]
            for _kind, data in received
        )
    else:
        assert all(
            "power: 6" in data["message"]
            and "0.1438" in data["message"]
            and "0.152" in data["message"]
            and "Electricity contract changed" in data["title"]
            for _kind, data in received
        )
    assert all("00:30–06:00" in data["message"] for _kind, data in received)
    assert hass.states.get("input_text.contract_notification").state == "change-1"

    await script.async_run()
    assert len(received) == int(persistent) + int(mobile)
    hass.states.async_set("sensor.contract_revision", "unavailable")
    await script.async_run()
    assert len(received) == int(persistent) + int(mobile)
